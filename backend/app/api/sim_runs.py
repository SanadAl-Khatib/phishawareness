"""Local runs - small simulations sent to the demo inbox (Phase 9c, area R: R1-R3 and R7-R9's run, draft,
approval, send, halt, complete, messages, open, report and trace - PLAN_PHASE9C_BUILD.md section 7).

An organisation's: `/api/v1/tenants/{tenant_id}/sim/...`, with enforce_tenant; the managers only (super admin,
org admin, operator), department viewers refused (decision 42). The trace and the run's explanation are
polled: they authenticate with security.require_roles_quiet, so a poll never keeps a session alive (SR-02).

R1 - the run and its audience (decisions 5, 20, 39, 42, 47; SR-05): POST /sim/runs makes a run only for an
organisation the super admin ticked on the AI provider screen (`ai_provider_tenants`) that has a company
profile, of `credential_harvest` or `link_only`, for one department's active people or for picked people -
each the organisation's own (one query by organisation), active and on a reserved domain - 1 to min(the
saved per-run cap, MAX_PEOPLE) of them. It makes the campaign (no GoPhish link, status draft), its sim_runs
row, one target a person carrying our own rid, and an audit row. A refusal makes nothing. The create and the
send take the organisation's lock - the roster writers' - before they read its people (lock_people; rf-1).
GET /sim/runs lists the organisation's runs, GET /sim/runs/{id} answers one - found by its id and the
organisation together (find_run) - and GET /sim/context answers what the run's form needs: the tick, the
newest company profile, the events and the people per run. No answer carries a rid. A write of the send or
an end that finds the run gone - deleted in Manage meanwhile - answers the run's 404, never another cause
(rf-2).

R2 - the draft (decisions 4, 15, 34, 39; SR-04, SR-05, CP-08, CP-09, CP-24; N3118, N3120): POST
/sim/runs/{id}/draft writes the run's draft - Claude's through K's code alone (drafting.write: the caps
inside it, the call under its deadline, the output gate, the store), the labelled simulated one by name, or
a copy of one of the organisation's earlier approved Claude drafts of another run, of the run's tier and
vector and of a kind its people are sent now (a kept draft, starting ready, passing the output gate as it is
now - N3494, N3495) - for every kind the run needs now (a Tier 3 run's people with no manager on
file get a second, Tier 2 draft), the organisation's tick and profile asked again at each draft. Every draft
is stored with its audit row (who generated what: the provider, the model asked, the model that served,
whether a fallback served it - N3462), and a draft that lands after the run was sent is not kept: its store
holds the run's row, as the send's claim does (N3465). A draft stored, or a kept draft copied, as Manage
deletes the run - or the kept draft's own run - answers the run's 404, or "not on offer", never a 500 (the
eighth adversarial check's re-1 and re-2; N3490-N3492); a Claude call made whose draft is not kept - its run
sent or deleted meanwhile - has an audit row of its own (re-5, N3496). The run's answer gives each draft its
preview - in our frame, as one person of the run will receive it (N3463) - and the kept drafts on offer. POST
/sim/runs/{id}/approve approves ONE draft by its id - a ready one, the newest of its kind, once, before the
send, the run's row held first - with its audit row (SR-04, CP-08). A kind's newest is of its drafts with
content: an attempt Claude refused, or one that failed, is no draft of it (the manager's call N3325).

R3 - the send (decisions 2, 4, 42; SR-04, SR-05; N3109): POST /sim/runs/{id}/send, with the "authorised"
tick, puts each person's message, in our fixed frame (frame()), into the demo inbox - nothing leaves this PC -
and records each person's "sent" event (source "simulation"; Phase 9c, D1 - _record_sent). It dates the run's
campaign at its own moment: what the scores count a campaign's age from (service.load_tenant_inputs), so a
run made days ahead of its send is as old as its send (N3660) - when it was made stays sim_runs.created_at.
Every person needs the approved draft of their kind - the run's own, or the Tier 2 draft for a Tier 3 run's
person with no manager on file at the send - each kind's NEWEST draft (of those with content - N3325),
approved, for the run's vector and the kind's tier; the refusal names who. Each of them passes the output
gate as it is now and is left as it is by it (N3579): one approved under an earlier gate is not sent as it
was, nor changed after its approval. And they are exactly the drafts the sender's page showed, when it names
them (`drafts` - N3580). The organisation still ticked
and with a profile, each person still active and on a reserved domain - checked again; a run with nobody
left in it (a roster delete removes a person's targets) is not sent, nor one with more people than the
people per run saved now (the super admin may have lowered it since the create - R7, N3422). A run is sent
once and never after it ended: its row's sent_at is written only while it is empty and the run has not
ended, so two sends never both store (N3213).
POST .../halt - the kill switch - and .../complete end a running run (running -> halted, running ->
completed), once and only after its send, each with its audit row; neither asks the tick (N3201). GET
.../messages answers the run's messages as the demo inbox shows them, each with its link made on read - none
when the person's target has no rid (N3214).

R8 - the open and the report (decision 22 (1); SR-05, SR-10, TR-01, N3112): POST .../messages/{mid}/open and
.../report - the demo inbox's Open and "Report phishing", a manager standing in for the person - record
"opened" and "reported" (source "inbox"), each once whatever recorded it before, through the store every
landing-page event takes (recipients.record_landing_events: the person's target row held, then asked again),
and only while the run is running - asked again under that hold, so one that waited while the run was ended
records nothing (N3510, N3575). On SQLite nothing is recorded once an end has committed; on Postgres an event
already past that question when it commits is stored a moment after it, and counts. The message found by the
organisation, the run and its id in one query. One audit row for each event stored; a repeat stores nothing,
takes no lock and answers the same Message (N3511).

R9 - the live trace (decision 23 (1); SR-02, N3121): GET .../trace - for each of the run's people when each
signal first came, their longest stay and, computed on read by the engine's own score_campaign on the tier and
vector the scores use (service.scored_as), the compromise depth and the penetration ratio: the figures a
Recompute then stores for each active person who did more than receive the message. It stores none for one
who has left: the run's explanation leaves them out too (N3113), the trace - as the run's other reads - does
not.
It writes nothing, reads as often for one person as for all, and is polled: it authenticates with
require_roles_quiet, so a poll never keeps a session alive.

R3's link (N3110): a message's only link is message_link(rid) - `<base>/sim/l?rid=<rid>`, our own landing
page on this PC. The base, landing_base(), is SIM_LANDING_BASE when it is http://127.0.0.1:<port> or
http://[::1]:<port>, else http://127.0.0.1:8000 - never localhost (the console's cookies' host, SR-06) and
never PUBLIC_BASE_URL; a value not taken is said once, never quoted (design call N3200).
"""
from __future__ import annotations

import math
import re
import secrets
import threading
import unicodedata
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.ai import caps, drafting, errors, gate, prompt
from app.api import schemas as s
from app.api import sim_schemas as ss
from app.api.manage.common import _audit, _require_tenant
from app.api.security import CurrentUser, enforce_tenant, require_roles, require_roles_quiet
from app.config import settings
from app.db import models as m
from app.db.base import get_db
from app.db.maintenance import normalise_email
from app.db.narrowed import of_tenant
from app.integrations.recipients import effective_tier, record_landing_events, records_landing
from app.logging_config import get_logger
from app.scoring.engine import CampaignContext, Event, score_campaign
from app.scoring.service import scored_as
from app.tenancy import lock_roster

log = get_logger(__name__)

router = APIRouter(prefix="/api/v1/tenants/{tenant_id}/sim", tags=["simulations"])

# decision 42 (1): the roles that may launch a GoPhish campaign today - organisation administrators and
# operators, and the super administrator (require_roles' own); a department viewer gets 403 on every /sim/
# route
_MANAGERS = require_roles("org_admin", "operator")
_MANAGERS_QUIET = require_roles_quiet("org_admin", "operator")     # the trace: polled, no activity (SR-02)

MAX_PEOPLE = 10            # people in a run at most, whatever cap is saved (decisions 5, 7; N3106's ceiling)
RESERVED_DOMAINS = (".example", ".test", ".invalid", ".localhost")    # RFC 2606 / 6761: no real mailbox
RID_BYTES = 16             # secrets.token_urlsafe(16): 22 characters, about 128 bits (decision 20 (1))
# the traced link's base (N3110): this PC's own address and a port 1-65535, as written - nothing after it
LANDING_DEFAULT = "http://127.0.0.1:8000"
LANDING_FORM = re.compile(r"http://(?:127\.0\.0\.1|\[::1\]):[1-9][0-9]{0,4}")
LANDING_NOT_TAKEN = ("SIM_LANDING_BASE is not http://127.0.0.1:<port> or http://[::1]:<port>, so it is not "
                     "used: a local run's links point at http://127.0.0.1:8000, this PC's own API")
# a Tier 1-2 message's made-up From address (N3109)
LOCAL_MAX = 64             # an address's local part at most (RFC 5321)
ADDRESS_MAX = 200          # sim_messages.sender_address's length
NO_REPLY = "no-reply"      # the local part when the sender role has no ASCII letter or digit

NOT_TICKED = ("The super administrator has not allowed this organisation to draft with Claude (the AI "
              "provider screen), so it cannot have a local run. Nothing was made.")
NO_PROFILE = ("This organisation has no company profile, so there is nothing to write a draft from (the "
              "demo seed writes one). Nothing was made.")
NOT_OURS = "Someone picked is not on this organisation's roster. Nothing was made."
LEFT = "A run takes active people only, and these have left: {names}. Nothing was made."
OFF_THE_RESERVED_DOMAINS = ("A local run reaches made-up people only - every address must be on a reserved "
                            "domain (.example, .test, .invalid or .localhost), and these are not: {names}. "
                            "Nothing was made.")
TOO_MANY = "A run takes at most {cap} people, and {n} were picked. Nothing was made."
DEPARTMENT_TOO_BIG = ("The department has {n} active people, and a run takes at most {cap} - pick people "
                      "instead. Nothing was made.")
DEPARTMENT_EMPTY = "The department has no active people on this organisation's roster. Nothing was made."
RUN_NOT_FOUND = "run not found"
# the send (R3)
NOT_AUTHORISED = ("Sending needs the authorised tick - that this run is an authorised exercise, as a GoPhish "
                  "launch asks. Nothing was sent.")
SENT_ONCE = "A run is sent once, from its draft, and this one is {status}. Nothing was sent."
SENT_ALREADY = "This run was sent already - a run is sent once. Nothing was sent."
NOT_TICKED_TO_SEND = ("The super administrator no longer allows this organisation to draft with Claude (the "
                      "AI provider screen), so its run cannot be sent. Nothing was sent.")
NO_PROFILE_TO_SEND = ("This organisation has no company profile, so its messages have no sending domain. "
                      "Nothing was sent.")
LEFT_TO_SEND = ("A run is sent to active people only, and these have left since it was made: {names}. "
                "Nothing was sent.")
OFF_TO_SEND = ("A local run reaches made-up people only - every address must be on a reserved domain "
               "(.example, .test, .invalid or .localhost), and these are not now: {names}. Nothing was sent.")
NOBODY_TO_SEND = ("This run has nobody in it now - everyone it was made for has been removed from the "
                  "roster since - so there is no one to send it to. Nothing was sent.")
OVER_THE_CAP_TO_SEND = ("A run is sent to at most {cap} people now - the people per run on the AI provider "
                        "screen, lowered since this run was made - and this one has {n}: make a smaller run. "
                        "Nothing was sent.")
ENDED_BEFORE_SENT = ("This run was halted or completed before it was sent, and an ended run never runs. "
                     "Nothing was sent.")
FAILS_THE_GATE_TO_SEND = ("The approved draft does not pass the output gate as it is now - the checks on a "
                          "draft's text have changed since it was approved: {which}. Write a new draft and "
                          "approve it. Nothing was sent.")
NOT_THE_DRAFTS_SHOWN = ("What would be sent is not what this page showed: another draft was approved since, "
                        "someone is sent another draft now, or someone was removed from the run. Read the "
                        "run again, then send what it shows. Nothing was sent.")
NOT_APPROVED = ("Each person needs the approved draft of their kind - the newest draft of that kind, "
                "approved, for this run's tier and vector - and these have none: {who}. Nothing was sent.")
KIND_LABELS = {m.DraftKind.main: "the run's draft",
               m.DraftKind.tier2_fallback: "the Tier 2 draft, for people with no manager on file"}
# the draft (R2)
DRAFTS_BEFORE_SEND = "A run is drafted before it is sent, and this one is {status}. Nothing was written."
NOT_TICKED_TO_DRAFT = ("The super administrator no longer allows this organisation to draft with Claude (the "
                       "AI provider screen), so its run cannot be drafted. Nothing was written.")
NO_PROFILE_TO_DRAFT = ("This organisation has no company profile, so there is nothing to write a draft from "
                       "(the demo seed writes one). Nothing was written.")
NOBODY_TO_DRAFT = ("This run has nobody in it now - everyone it was made for has been removed from the "
                   "roster since - so there is no one to write a draft for. Nothing was written.")
KIND_NOT_NEEDED = ("Nobody in this run is sent {label} now - whose draft a person gets follows their manager "
                   "on file. Nothing was written.")
EVENTS_NOT_OURS = "An event chosen is not one of this organisation's. Nothing was written."
TOO_MANY_EVENTS = (f"A draft takes at most {prompt.EVENTS_MAX} of the organisation's events. Nothing was "
                   "written.")
KEPT_NOT_ON_OFFER = ("This is not a kept draft on offer for this run - one of this organisation's approved "
                     "Claude drafts of another run, written for this run's tier and vector, of a kind the "
                     "run takes. Nothing was written.")
KEPT_FAILS_THE_GATE = ("This kept draft does not pass the output gate as it is now - the checks on what "
                       "Claude writes have changed since it was approved - so it was not copied: write a new "
                       "draft, or use the simulated one. Nothing was written.")
SENT_WHILE_DRAFTING = ("This run was sent, halted or completed while the draft was being written, so the "
                       "draft was not kept - a draft is for a run not yet sent. Nothing was written.")
SECOND_NOT_WRITTEN = ("The run's draft was written; the Tier 2 draft, for the people with no manager on "
                      "file, was not: {why}")
KEPT_MAX = 10              # the kept drafts on offer for a run at most, the newest approval first
# the approval (R2)
APPROVES_BEFORE_SEND = ("A draft is approved before its run is sent, and this run is {status}. Nothing was "
                        "approved.")
APPROVED_AFTER_SEND = ("This run was sent, halted or completed meanwhile - a draft is approved before its "
                       "run is sent. Nothing was approved.")
NOT_THIS_RUNS_DRAFT = "This run has no such draft. Nothing was approved."
APPROVED_ALREADY = "This draft is approved already - a draft is approved once. Nothing was changed."
NOT_READY = ("Only a ready draft is approved, and this one is {status} - write another, or use the simulated "
             "draft or a kept one. Nothing was approved.")
NOT_THE_NEWEST = ("A newer draft of this kind was written since, and a send takes the newest - approve that "
                  "one. Nothing was approved.")
NOT_FOR_THIS_RUN = ("This draft was written for another tier or attack vector than this run's, so it cannot "
                    "be sent - write a new one. Nothing was approved.")
FAILS_THE_GATE_TO_APPROVE = ("This draft does not pass the output gate as it is now - the checks on a "
                             "draft's text have changed since it was written - so it cannot be sent: write a "
                             "new draft, or use the simulated one. Nothing was approved.")
# a call refused before anything left this PC with one of errors.py's own kinds - as K7 answers them (N3377)
_NOT_SENT_STATUS = {errors.NO_KEY: 409, errors.KEY_UNREADABLE: 409, errors.ENVIRONMENT: 503, errors.BUSY: 503}
# halt and complete (R3)
HALTS_WHEN_RUNNING = "A run halts only while it is running, and this one is {status}. Nothing was changed."
COMPLETES_WHEN_RUNNING = ("A run completes only while it is running, and this one is {status}. Nothing was "
                          "changed.")
ENDED_ALREADY = "This run was halted or completed already. Nothing was changed."
NEVER_SENT = "This run was never sent, so there is nothing to halt or complete. Nothing was changed."
# the open and the report (R8)
MESSAGE_NOT_FOUND = "message not found"
RECORDS_WHEN_RUNNING = ("An open or a report is recorded only while the run is running, and this one is "
                        "{status}. Nothing was recorded.")
ENDED_SO_NOT_RECORDED = ("This run was halted or completed already, and an ended run records nothing. "
                         "Nothing was recorded.")

_READ_REFUSALS = s.refusals(401, 403, 404)
_SEND_REFUSALS = {
    **s.refusals(401, 403, 404),
    409: {"model": s.ErrorOut,
          "description": "The run cannot be sent: it is not a draft (a run is sent once, and an ended run "
                         "never runs), the super administrator no longer allows the organisation, it has no "
                         "company profile, it has nobody in it, it has more people than the people per run "
                         "saved now, someone has no approved draft of their kind (named), the drafts it "
                         "would send are not the ones named in `drafts`, or an approved draft does not pass "
                         "the output gate as it is now. Nothing was sent."},
    422: {"description": "A body of the wrong shape (FastAPI's list: `authorized` is true or false, `drafts` "
                         "a list of ids or left out, nothing else) - or a sentence (`detail`): the "
                         "authorised tick not given, someone who left since the run was made, an address off "
                         "the reserved domains (named). Nothing was sent."},
}
_END_REFUSALS = {
    **s.refusals(401, 403, 404),
    409: {"model": s.ErrorOut,
          "description": "The run is not running - it was never sent, or it was halted or completed "
                         "already. Nothing was changed."},
}
_STAND_IN_REFUSALS = {
    **s.refusals(401, 403, 404),
    409: {"model": s.ErrorOut,
          "description": "The run is not running - it was halted or completed, meanwhile too. Nothing was "
                         "recorded."},
}
_DRAFT_REFUSALS = {
    **s.refusals(401, 403, 404),
    409: {"model": s.ErrorOut,
          "description": "The run is not drafted: it is not a draft any more (or it was sent while its draft "
                         "was written - that draft not kept), the super administrator no longer allows the "
                         "organisation, it has no company profile, it has nobody in it, nobody in it is sent "
                         "the kind asked, a draft is being written for it now, a kept draft does not pass "
                         "the output gate as it is now, no Claude key is set or the saved one cannot be read "
                         "with this server's key, or this call's worst case alone is more than the daily "
                         "dollar cap. Nothing was written."},
    422: {"description": "A body of the wrong shape (FastAPI's list - a `use` other than claude, simulated "
                         "or kept; a kept draft without its id, or an id without use kept; events or a kind "
                         "with a kept draft; a field not named) - or a sentence (`detail`): an event that is "
                         "not the organisation's, more events than a draft takes, a kept draft not on offer "
                         "for the run. Nothing was written."},
    429: {"model": s.ErrorOut,
          "description": "The daily draft cap or dollar cap (Retry-After: to midnight UTC, or 30 s while a "
                         "call in flight holds the room), or two calls to Claude in flight (Retry-After 30). "
                         "Nothing was sent or written - for a Tier 3 run's second draft, the sentence says "
                         "the run's own was written."},
    503: {"model": s.ErrorOut,
          "description": "Calls to Claude are off on this server (AI_DRAFTS), the breaker is open "
                         "(Retry-After: its seconds left), the environment sets ANTHROPIC_CUSTOM_HEADERS, or "
                         "every worker that calls Claude was busy. Nothing was sent or written."},
}
_APPROVE_REFUSALS = {
    **s.refusals(401, 403, 404),
    409: {"model": s.ErrorOut,
          "description": "The draft is not approved: its run is not a draft any more (sent, halted or "
                         "completed - meanwhile too), it is approved already, it is not ready (refused or "
                         "failed), a newer draft of its kind was written since, it was written for another "
                         "tier or attack vector than the run's, or it does not pass the output gate as it "
                         "is now. Nothing was approved."},
    422: {"description": "A body of the wrong shape (FastAPI's list: `draft`, an id, and nothing else) - or "
                         "a sentence (`detail`): the run has no such draft (another run's or "
                         "organisation's - naming nothing of it). Nothing was approved."},
}
_CREATE_REFUSALS = {
    **s.refusals(401, 403, 404),
    409: {"model": s.ErrorOut,
          "description": "The organisation cannot have a local run: the super administrator has not ticked "
                         "it on the AI provider screen, or it has no company profile. Nothing was made."},
    422: {"description": "A body of the wrong shape (FastAPI's list - a vector other than "
                         "credential_harvest or link_only among them, or both audiences, or neither) - or a "
                         "sentence (`detail`): someone picked not on the organisation's roster (naming "
                         "nothing of them), someone who left, an address off the reserved domains, more "
                         "people than the cap, or a department with no active people. Nothing was made."},
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _value(v) -> str:
    return v.value if hasattr(v, "value") else v


def landing_base_of(value: str) -> str | None:
    """`value` when it is one of the two bases a local run's link may have - http://127.0.0.1:<port> or
    http://[::1]:<port>, the port 1-65535 as written (no leading zero) and nothing after it - else None."""
    if LANDING_FORM.fullmatch(value) and int(value.rsplit(":", 1)[1]) <= 65535:
        return value
    return None


_landing_lock = threading.Lock()
_landing_said = False         # whether a base not taken has been said in this process


def landing_base() -> str:
    """The base of every local run's link: SIM_LANDING_BASE when landing_base_of() takes it; unset or empty,
    LANDING_DEFAULT; any other value LANDING_DEFAULT too, said once as a WARNING - never its value, which may
    hold a user and a password (N3200)."""
    global _landing_said
    value = settings.SIM_LANDING_BASE
    if not value:
        return LANDING_DEFAULT
    if landing_base_of(value) is not None:
        return value
    with _landing_lock:
        if not _landing_said:
            _landing_said = True
            log.warning(LANDING_NOT_TAKEN)
    return LANDING_DEFAULT


def message_link(rid: str) -> str:
    """A person's traced link - the only link of their message (R3): our landing page with their target's
    rid, one query value whatever it holds."""
    return f"{landing_base()}/sim/l?rid={quote(rid, safe='')}"


def is_reserved_address(address: str) -> bool:
    """A made-up person's address (SR-05): the text after its last "@", lower-cased, ends with one of
    RESERVED_DOMAINS - and there is exactly one "@", with something before it (a second "@" is refused, so
    no reading of the address finds another domain)."""
    local, _, domain = address.rpartition("@")
    if not local or "@" in local:          # no "@" at all leaves `local` empty too
        return False
    return domain.lower().endswith(RESERVED_DOMAINS)


def people_cap(db: Session) -> int:
    """How many people a run may take: the AI provider's saved cap (its one row; the default 10 without
    one), never more than MAX_PEOPLE. Its column alone - the row's key is never read."""
    saved = db.execute(select(m.AIProvider.per_run_cap)
                       .where(m.AIProvider.id == m.AI_PROVIDER_ROW)).scalar_one_or_none()
    return min(MAX_PEOPLE if saved is None else saved, MAX_PEOPLE)


def is_ticked(db: Session, tenant_id: str) -> bool:
    """Did the super administrator allow this organisation to draft with Claude (decision 5)?"""
    return db.execute(select(m.AIProviderTenant.tenant_id)
                      .where(m.AIProviderTenant.tenant_id == tenant_id)).first() is not None


def newest_profile(db: Session, tenant_id: str):
    """The organisation's company profile - its newest row when it has several (`company_profiles.tenant_id`
    is not unique; TR-02, CP-09) - as the four fields a run reads: org_name, industry, locale,
    sending_domain. Never `key_contacts` (K5's never-list). None: no profile."""
    p = m.CompanyProfile
    return db.execute(select(p.org_name, p.industry, p.locale, p.sending_domain)
                      .where(p.tenant_id == tenant_id)
                      .order_by(p.created_at.desc(), p.id.desc()).limit(1)).first()


def lock_people(db: Session, tenant_id: str) -> None:
    """The organisation's lock - the one every roster writer takes before it writes, tenancy.lock_roster
    itself - taken by a run's create and send before they read its people (the sixth adversarial check's
    rf-1): a roster delete then waits for the run's commit, or the run reads the roster after the delete's -
    never a person deleted between the read and the write (a FOREIGN KEY failure, a 500). By the row's id,
    never the row (N3460, N3539): a secret of the organisation this server cannot read fails no create and
    no send (N2984). On SQLite the database's write lock, taken as the request's first write."""
    lock_roster(db, tenant_id)


def find_run(db: Session, tenant_id: str, run_id: str) -> tuple[m.Campaign, m.SimRun]:
    """A local run of the organisation in the path - its campaign and its sim_runs row - by its id AND the
    organisation, in one query: another organisation's run, or a campaign that is not a local run, is 404
    (SR-05)."""
    c, r = m.Campaign, m.SimRun
    found = (db.query(c, r).join(r, r.campaign_id == c.id)
             .filter(r.campaign_id == run_id, r.tenant_id == tenant_id, c.tenant_id == tenant_id).first())
    if found is None:
        raise HTTPException(404, RUN_NOT_FOUND)
    return found[0], found[1]


def _names(people) -> str:
    return ", ".join(e.full_name for e in people)


def _audience(db: Session, tenant_id: str, body: ss.RunCreate) -> list[m.Employee]:
    """The run's people, every guard of R1's audience checked: the organisation's own, active, on a reserved
    domain, 1 to people_cap() of them. Refused (422) with a sentence; a picked id that is not the
    organisation's is named nowhere (SR-05)."""
    cap = people_cap(db)
    e = m.Employee
    if body.employee_ids is not None:
        if len(body.employee_ids) > cap:
            raise HTTPException(422, TOO_MANY.format(cap=cap, n=len(body.employee_ids)))
        found = {p.id: p for p in db.query(e).filter(e.tenant_id == tenant_id, e.id.in_(body.employee_ids))}
        if len(found) != len(body.employee_ids):
            raise HTTPException(422, NOT_OURS)
        people = [found[i] for i in body.employee_ids]
        left = [p for p in people if not p.active]
        if left:
            raise HTTPException(422, LEFT.format(names=_names(left)))
    else:
        mine = (e.tenant_id == tenant_id, e.department == body.department, e.active.is_(True))
        n = db.query(func.count(e.id)).filter(*mine).scalar()
        if n == 0:
            raise HTTPException(422, DEPARTMENT_EMPTY)
        if n > cap:
            raise HTTPException(422, DEPARTMENT_TOO_BIG.format(n=n, cap=cap))
        people = db.query(e).filter(*mine).order_by(e.full_name, e.id).all()
    off = [p for p in people if not is_reserved_address(p.email)]
    if off:
        raise HTTPException(422, OFF_THE_RESERVED_DOMAINS.format(names=_names(off)))
    return people


# the statuses of a draft with content - a refused or failed attempt has none, and is no draft of its kind:
# never its newest (the manager's call N3325 - the eighth adversarial check's re-3)
WRITTEN = (m.DraftStatus.ready, m.DraftStatus.approved)


def _drafts(db: Session, campaign: m.Campaign) -> list[m.AIDraft]:
    """The run's drafts, the oldest first - by when each was made, then by kind (a Tier 3 run's two of one
    request may share the moment - this PC's clock steps about every 2 ms - and the run's own is written
    first: design call N3497), then by id."""
    d = m.AIDraft
    return (db.query(d).filter(d.tenant_id == campaign.tenant_id, d.campaign_id == campaign.id)
            .order_by(d.created_at, d.kind, d.id).all())


def rescued(d: m.AIDraft) -> bool:
    """Whether a fallback model served the draft (design call N3462; the key sitting: Claude Opus 5.5 declined
    a sample and the server-side fallback's claude-opus-4-8 wrote it): ai_drafts keeps no column for it, but
    its usage keeps each attempt's type - a "fallback_message" attempt marks the rescue, unless the whole
    chain refused (claude.read's own rule). A kept copy keeps its source's usage, and so says it too."""
    return d.status != m.DraftStatus.refused and any(
        isinstance(attempt, dict) and attempt.get("type") == "fallback_message" for attempt in d.usage or [])


def _draft_out(d: m.AIDraft, preview: ss.PreviewOut | None = None) -> ss.DraftRowOut:
    """The plan's `DraftRow`; its content the gated fields, `red_flags` empty when none were given (5.6); and
    whether a fallback served it and its preview (N3462, N3463)."""
    content = None if d.content is None else ss.DraftOut(**{**d.content,
                                                            "red_flags": d.content.get("red_flags") or []})
    return ss.DraftRowOut(
        id=d.id, kind=_value(d.kind), tier=d.tier, provider=_value(d.provider), status=_value(d.status),
        model_asked=d.model_asked, model_served=d.model_served, cost_micro_usd=d.cost_micro_usd,
        elapsed_ms=d.elapsed_ms, stop_reason=d.stop_reason, refusal_category=d.refusal_category,
        error_kind=d.error_kind, content=content, kept_from_at=d.kept_from_at, created_at=d.created_at,
        created_by=d.created_by, approved_at=d.approved_at, approved_by=d.approved_by, rescued=rescued(d),
        preview=preview)


def _unsent(run: m.SimRun) -> bool:
    return run.sent_at is None and run.halted_at is None and run.completed_at is None


def _previews(db: Session, campaign: m.Campaign, run: m.SimRun, drafts: list[m.AIDraft]) -> dict:
    """Each draft's preview (N3463; R2: "the approval shows the draft in our frame as one person of the run
    will receive it"), by the draft's id - while the run is not sent and has its profile (the sending
    domain): the draft framed (frame()) for the first by name of the run's people its kind is for, by their
    effective tier now (the send's rule), a Tier 3 message from their own manager. A draft with no content,
    or of a kind nobody is sent now, has none."""
    if not _unsent(run) or not any(d.content is not None for d in drafts):
        return {}
    profile = newest_profile(db, campaign.tenant_id)
    if profile is None:
        return {}
    first: dict[m.DraftKind, m.Employee] = {}
    for _, e in _people(db, campaign):
        first.setdefault(_kind(campaign.tier, effective_tier(campaign.tier, e)), e)
    managers = _managers(db, campaign.tenant_id, [e for e in first.values()
                                                  if effective_tier(campaign.tier, e) == 3])
    out = {}
    for d in drafts:
        e = first.get(d.kind)
        if d.content is None or e is None:
            continue
        sender = managers[normalise_email(e.manager_email)] if effective_tier(campaign.tier, e) == 3 else None
        framed = frame(d.content, e.full_name, profile.sending_domain, sender)
        out[d.id] = ss.PreviewOut(full_name=e.full_name, sender_name=framed["sender_name"],
                                  sender_address=framed["sender_address"], subject=framed["subject"],
                                  body=ss.MessageBodyOut(**framed["body"]))
    return out


def _on_offer(campaign: m.Campaign, kinds: list[m.DraftKind] | None = None):
    """The rule of a kept draft on offer for the run (decision 34, N3118; SR-04, SR-05), as SQL: one of the
    organisation's drafts of another run (design call N3495, re-6: the run's own approved draft copied into
    it would only make a ready copy its kind's newest), approved, written by Claude, for the run's vector - of
    the run's own kind at its tier, or in a Tier 3 run of the Tier 2 draft's kind at Tier 2; `kinds`: of these
    kinds alone."""
    d = m.AIDraft
    tiers = {m.DraftKind.main: campaign.tier}
    if campaign.tier == 3:
        tiers[m.DraftKind.tier2_fallback] = 2
    return and_(d.tenant_id == campaign.tenant_id, d.campaign_id != campaign.id,
                d.status == m.DraftStatus.approved, d.provider == m.DraftProvider.anthropic,
                d.vector == campaign.attack_vector,
                or_(*(and_(d.kind == kind, d.tier == tier) for kind, tier in tiers.items()
                      if kinds is None or kind in kinds)))


def _kept(db: Session, campaign: m.Campaign, run: m.SimRun) -> list[m.AIDraft]:
    """The kept drafts on offer for the run - none once it is sent: of the kinds its people are sent now
    (_kinds_needed - N3495, re-6: a Tier 2 draft for a Tier 3 run whose people all have a manager would be
    refused), KEPT_MAX of them, the newest approval first, in one query (each with its content: an approved
    draft always has it)."""
    kinds = _kinds_needed(db, campaign) if _unsent(run) else []
    if not kinds:
        return []
    d = m.AIDraft
    found = (db.query(d).filter(_on_offer(campaign, kinds)).order_by(d.approved_at.desc(), d.id.desc())
             .limit(KEPT_MAX).all())
    return [k for k in found if k.content is not None]


def _run_out(db: Session, campaign: m.Campaign, run: m.SimRun) -> ss.RunOut:
    """The plan's `Run`: its people by name (each with their department now, and the tier they would be sent
    now - once the run is sent, their target's: design call N3624); its drafts, the oldest first, each with
    its preview while the run is not sent; the kept drafts on offer."""
    t, e = m.CampaignTarget, m.Employee
    people = (db.query(t.employee_id, e.full_name, e.department, e.manager_email, t.effective_tier)
              .join(e, e.id == t.employee_id)
              .filter(of_tenant(t.tenant_id, campaign.tenant_id), t.campaign_id == campaign.id,
                      e.tenant_id == campaign.tenant_id)
              .order_by(e.full_name, e.id).all())
    drafts = _drafts(db, campaign)
    previews = _previews(db, campaign, run, drafts)
    return ss.RunOut(
        id=campaign.id, name=campaign.name, tier=campaign.tier, vector=_value(campaign.attack_vector),
        status=_value(campaign.status), department=run.department,
        people=[ss.RunPersonOut(employee_id=p.employee_id, full_name=p.full_name, department=p.department,
                                effective_tier=effective_tier(campaign.tier, p) if _unsent(run)
                                else p.effective_tier) for p in people],
        created_at=run.created_at, created_by=run.created_by, sent_at=run.sent_at, sent_by=run.sent_by,
        halted_at=run.halted_at, halted_by=run.halted_by, completed_at=run.completed_at,
        completed_by=run.completed_by, drafting_since=run.drafting_since,
        drafts=[_draft_out(d, previews.get(d.id)) for d in drafts],
        kept=[ss.KeptOut(id=k.id, kind=_value(k.kind), approved_at=k.approved_at)
              for k in _kept(db, campaign, run)])


# --- our fixed frame (R3; N3109, TR-28) -------------------------------------------------------------------
def first_name(full_name: str) -> str:
    """The greeting's name: the first word of the person's full name - there is no first-name column
    (TR-28). Empty when the name has no word."""
    words = full_name.split()
    return words[0] if words else ""


def greeting_for(greeting: str, full_name: str) -> str:
    """The draft's greeting - written without a name (5.4's schema) - with the person's first name: before
    the greeting's closing punctuation ("Hello," -> "Hello Ann,"), or after its last word when it has none
    ("Dear" -> "Dear Ann"). The greeting as it is when the name has no word."""
    name = first_name(full_name)
    if not name:
        return greeting
    words = greeting.rstrip()
    end = len(words)
    while end and unicodedata.category(words[end - 1]) == "Po":     # , . ! ? : ; and their kin
        end -= 1
    words, closing = words[:end].rstrip(), words[end:]
    return f"{words} {name}{closing}" if words else f"{name}{closing}"


def made_up_address(sender_role: str, sending_domain: str) -> str:
    """A Tier 1-2 message's From address (N3109): made up from the draft's sender role - its letters and
    digits as ASCII, lower case, its words joined by dots ("IT Service Desk" -> it.service.desk; NO_REPLY when
    it has none) - on the profile's sending domain. The local part at most LOCAL_MAX characters, and short
    enough for the whole to fit ADDRESS_MAX (the column's length) - cut there when even NO_REPLY does not."""
    domain = sending_domain.strip().lower()
    plain = unicodedata.normalize("NFKD", sender_role).encode("ascii", "ignore").decode("ascii").lower()
    room = max(0, min(LOCAL_MAX, ADDRESS_MAX - 1 - len(domain)))
    local = ".".join(re.findall(r"[a-z0-9]+", plain))[:room].strip(".") or NO_REPLY
    return f"{local}@{domain}"[:ADDRESS_MAX]


def frame(content: dict, full_name: str, sending_domain: str, manager: tuple[str, str] | None = None) -> dict:
    """One person's message in our fixed frame (R3) - the columns of its sim_messages row. The From line:
    `manager` - their own manager's name and address - for a Tier 3 message, else the draft's sender role at
    a made-up address on the sending domain (N3109). The draft's subject. The body: the greeting with the
    person's first name (TR-28), the draft's paragraphs, button label and sign-off - Claude's text as plain
    text, nothing added or taken. No link: a message's one link is made on read from its target's rid
    (message_link)."""
    role = content["sender_role"]
    sender_name, sender_address = manager or (role, made_up_address(role, sending_domain))
    return {"sender_name": sender_name, "sender_address": sender_address, "subject": content["subject"],
            "body": {"greeting": greeting_for(content["greeting"], full_name),
                     "paragraphs": list(content["paragraphs"]), "button_label": content["button_label"],
                     "sign_off": content["sign_off"]}}


def _managers(db: Session, tenant_id: str, people: list[m.Employee]) -> dict[str, tuple[str, str]]:
    """The From line of each Tier 3 message (N3109), by the person's manager_email as the platform spells
    it (normalise_email): the manager's name and address from this organisation's roster - still active or
    not - or, when the manager is not on it, the address in both places."""
    wanted = {normalise_email(p.manager_email) for p in people}
    if not wanted:
        return {}
    e = m.Employee
    named = dict(db.query(e.email, e.full_name).filter(e.tenant_id == tenant_id, e.email.in_(wanted)).all())
    return {address: (named.get(address, address), address) for address in wanted}


def _kind(run_tier: int, tier: int) -> m.DraftKind:
    """Whose draft a person's message is (decision 4 (1), N3120): a Tier 3 run's person at Tier 2 - no
    manager on file - gets the Tier 2 draft; everyone else the run's own."""
    return m.DraftKind.tier2_fallback if run_tier == 3 and tier == 2 else m.DraftKind.main


def _written_for(draft: m.AIDraft, campaign: m.Campaign) -> bool:
    """Whether a draft is written for the run's vector and its kind's tier - the run's own, 2 for the Tier 2
    draft."""
    tier = 2 if draft.kind == m.DraftKind.tier2_fallback else campaign.tier
    return draft.tier == tier and draft.vector == campaign.attack_vector


def _passes_the_gate(content: dict) -> bool:
    """Whether a stored draft's content passes the output gate as it is now (gate.check) AND is left as it is:
    a text today's gate would change is not the one approved, and an approved draft's content never changes
    (SR-04; design call N3579). The gate leaves its own output as it is, so only a gate changed since refuses
    one it let through."""
    try:
        return gate.check(content) == {"red_flags": [], **content}
    except gate.GateFailed:
        return False


def _sendable(draft: m.AIDraft | None, campaign: m.Campaign) -> bool:
    """Whether a kind's newest draft may be sent (SR-04): approved, with its content, and written for the
    run."""
    return (draft is not None and draft.status == m.DraftStatus.approved and draft.content is not None
            and _written_for(draft, campaign))


def _people(db: Session, campaign: m.Campaign) -> list[tuple[m.CampaignTarget, m.Employee]]:
    """The run's people - its targets, each with its person - by name."""
    t, e = m.CampaignTarget, m.Employee
    return (db.query(t, e).join(e, e.id == t.employee_id)
            .filter(of_tenant(t.tenant_id, campaign.tenant_id), t.campaign_id == campaign.id,
                    e.tenant_id == campaign.tenant_id)
            .order_by(e.full_name, e.id).all())


@router.post("/runs", response_model=ss.RunOut, status_code=201, responses=_CREATE_REFUSALS)
def create_run(tenant_id: str, body: ss.RunCreate, db: Session = Depends(get_db),
               user: CurrentUser = Depends(_MANAGERS)):
    """A new local run (R1) - its campaign, its sim_runs row, one target a person and the audit row."""
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    lock_people(db, tenant_id)           # before the people are read (rf-1)
    if not is_ticked(db, tenant_id):
        raise HTTPException(409, NOT_TICKED)
    if newest_profile(db, tenant_id) is None:
        raise HTTPException(409, NO_PROFILE)
    people = _audience(db, tenant_id, body)
    now = _now()
    vector = m.AttackVector(body.vector)
    campaign = m.Campaign(tenant_id=tenant_id, name=body.name, tier=body.tier, attack_vector=vector,
                          status=m.CampaignStatus.draft, external_ref=None, created_at=now)
    db.add(campaign)
    db.flush()
    run = m.SimRun(campaign_id=campaign.id, tenant_id=tenant_id, department=body.department,
                   created_at=now, created_by=user.email)
    db.add(run)
    db.add_all(m.CampaignTarget(tenant_id=tenant_id, campaign_id=campaign.id, employee_id=p.id,
                                assigned_vector=vector, effective_tier=effective_tier(body.tier, p),
                                gophish_rid=secrets.token_urlsafe(RID_BYTES)) for p in people)
    _audit(db, tenant_id, user.email, "create_sim_run",
           {"run": campaign.id, "name": body.name, "tier": body.tier, "vector": body.vector,
            "department": body.department, "people": sorted(p.id for p in people)})
    db.commit()
    return _run_out(db, campaign, run)


# --- R2: the draft (decisions 4, 15, 34, 39; SR-04, SR-05, CP-08, CP-09, CP-24, N3118, N3120, N3128) -------
def _kinds_needed(db: Session, campaign: m.Campaign) -> list[m.DraftKind]:
    """The kinds of draft the run's people are sent now, in DraftKind's order - each person's by their
    effective tier now (_kind, the send's own rule): the run's own, and in a Tier 3 run the Tier 2 draft for
    its people with no manager on file (decision 4 (1), N3120)."""
    have = {_kind(campaign.tier, effective_tier(campaign.tier, e)) for _, e in _people(db, campaign)}
    return [kind for kind in m.DraftKind if kind in have]


def _drafting(run: m.SimRun) -> bool:
    """Whether a draft is being written for the run now: its slot (K6's drafting_since) held, by
    caps.slot_held's rule - taken, not stale, and not ahead of the clock."""
    return caps.slot_held(run.drafting_since, _now())


def _hold_unsent(db: Session, run_id: str, refusal: str) -> None:
    """The run's own row held - a no-op write of it, made only while the run is not sent and has not ended -
    before a draft is stored or approved (design call N3465): a send's claim, a write of the same row, waits
    for this request's commit (and then reads the drafts it stored), or this request waits for the send's and
    finds the run sent. Not there: the run's 404; sent or ended: 409 `refusal`. Its campaign's row is taken
    first, FOR KEY SHARE on Postgres (design call N3492; re-2): the order Manage's delete takes them - the
    campaign, then the run's row by its cascade - so a delete of the run waits for this request's commit,
    never a deadlock with the draft's INSERT, whose foreign key asks the campaign's row after the run's (the
    send's and an edit's writes of the campaign do not wait for it). SQLite: nothing - one writer."""
    db.execute(select(m.Campaign.id).where(m.Campaign.id == run_id)
               .with_for_update(read=True, key_share=True))
    held = db.execute(update(m.SimRun)
                      .where(m.SimRun.campaign_id == run_id, m.SimRun.sent_at.is_(None),
                             m.SimRun.halted_at.is_(None), m.SimRun.completed_at.is_(None))
                      .values(created_by=m.SimRun.created_by).execution_options(synchronize_session=False))
    if held.rowcount != 1:
        _still_there(db, run_id)
        raise HTTPException(409, refusal)


def _draft_audit(d: m.AIDraft, use: str) -> dict:
    """Who generated what (spec :213, CP-08): the run, the draft, its kind, how it was asked for, the
    provider, its status, the model asked and the model that served, whether a fallback served it, its
    estimated cost, why it failed or was refused, the events it used and the draft it was kept from."""
    return {"run": d.campaign_id, "draft": d.id, "kind": _value(d.kind), "use": use,
            "provider": _value(d.provider), "status": _value(d.status), "model_asked": d.model_asked,
            "model_served": d.model_served, "rescued": rescued(d), "cost_micro_usd": d.cost_micro_usd,
            "error_kind": d.error_kind, "refusal_category": d.refusal_category,
            "events": list(d.events_used or []), "kept_from": d.kept_from_id}


def _came_to(call: m.AIDraft | drafting.Outcome, by_fallback: bool) -> dict:
    """What a call to Claude came to, for its "not kept" audit row: what was asked, served and paid - `call`,
    the draft's row as its store saw it, or K's outcome of a run deleted meanwhile (N3577) - and why it failed
    or was refused, as a stored draft's row says (_draft_audit; N3582): the cost is the estimate from the
    answer's usage, so a call with no answer reads 0 whatever the day keeps for it."""
    return {"status": _value(call.status), "model_asked": call.model_asked, "model_served": call.model_served,
            "rescued": by_fallback, "cost_micro_usd": call.cost_micro_usd, "error_kind": call.error_kind,
            "refusal_category": call.refusal_category}


class _NotKept(Exception):
    """The store of a Claude draft found its run sent or gone (`then`'s hold): the refusal to answer, and what
    the call came to as the store saw it - for its "not kept" audit row (re-5)."""

    def __init__(self, refusal: HTTPException, row: m.AIDraft):
        super().__init__(refusal.detail)
        self.refusal = refusal
        self.why = "deleted" if refusal.status_code == 404 else "sent"
        self.called = _came_to(row, rescued(row))


def _not_kept(db: Session, tenant_id: str, run_id: str, user: CurrentUser, kind: m.DraftKind, called: dict,
              why: str) -> None:
    """A call to Claude made - the organisation's profile and events sent, its cost counted on the day -
    whose draft was not kept: the run sent (why "sent" - sent, halted or completed meanwhile) or deleted
    ("deleted") while it was being written. Who asked for it, the provider, the models and the cost (spec
    :213, CP-08 - the eighth adversarial check's re-5), in its own audit row and its own transaction: the
    store's was rolled back, so nothing else records it (design call N3496)."""
    _audit(db, tenant_id, user.email, "draft_sim_run_not_kept",
           {"run": run_id, "kind": kind.value, "use": drafting.CLAUDE,
            "provider": m.DraftProvider.anthropic.value, **called, "why": why})
    db.commit()


def _stored(user: CurrentUser, use: str):
    """drafting.write's `then` - the store's last step, in its transaction: a call that never left this PC
    is no draft (every worker busy: nothing was sent, and the caps gave its count back - N3343; as K7 answers
    it, N3377); the run's row held, still not sent (N3465) - a Claude draft's call made, its run sent or gone:
    _NotKept, for its own audit row (re-5); the audit row."""
    def then(db: Session, row: m.AIDraft) -> None:
        kind = errors.KINDS.get(row.error_kind or "")
        if row.provider == m.DraftProvider.anthropic and kind is not None and not kind.sent:
            raise HTTPException(_NOT_SENT_STATUS.get(row.error_kind, 503), kind.sentence)
        try:
            _hold_unsent(db, row.campaign_id, SENT_WHILE_DRAFTING)
        except HTTPException as refused:
            if row.provider == m.DraftProvider.anthropic:
                raise _NotKept(refused, row) from None
            raise
        _audit(db, row.tenant_id, user.email, "draft_sim_run", _draft_audit(row, use))
    return then


def _write(db: Session, campaign: m.Campaign, user: CurrentUser, kind: m.DraftKind,
           body: ss.DraftIn) -> drafting.Stored:
    """One draft of `kind` written by K's code (drafting.write - the caps inside it, no spend given) and
    stored; each of its refusals answered with its own status and sentence, nothing sent or stored - a Claude
    call made whose draft is not kept (its run sent or deleted meanwhile) with its own audit row (re-5)."""
    run_id, tenant_id = campaign.id, campaign.tenant_id     # kept: a failed store's rollback expires the row
    try:
        return drafting.write(db, tenant_id=tenant_id, campaign_id=run_id, actor=user.email,
                              kind=kind.value, use=body.use, event_ids=body.events,
                              then=_stored(user, body.use))
    except _NotKept as not_kept:                  # its store found the run sent or gone, after the call
        _not_kept(db, tenant_id, run_id, user, kind, not_kept.called, not_kept.why)
        raise not_kept.refusal from None
    except drafting.RunGone as gone:              # deleted during the call, or as its draft was stored (re-1)
        call = gone.outcome
        if call.provider == drafting.ANTHROPIC and (call.error is None or call.error.sent):
            _not_kept(db, tenant_id, run_id, user, kind, _came_to(call, call.rescued), "deleted")
        raise HTTPException(404, RUN_NOT_FOUND) from None
    except caps.Refused as refused:
        raise HTTPException(refused.status, refused.message, headers=refused.headers or None) from None
    except errors.AIError as refused:             # the key read, before anything was reserved or sent (CP-13)
        raise HTTPException(_NOT_SENT_STATUS.get(refused.kind, 503), refused.message) from None
    except prompt.NotALocalRun:                   # gone before the call: nothing sent
        raise HTTPException(404, RUN_NOT_FOUND) from None
    except prompt.NotTicked:
        raise HTTPException(409, NOT_TICKED_TO_DRAFT) from None
    except prompt.NoProfile:
        raise HTTPException(409, NO_PROFILE_TO_DRAFT) from None
    except prompt.EventsNotOurs:
        raise HTTPException(422, EVENTS_NOT_OURS) from None
    except prompt.TooManyEvents:
        raise HTTPException(422, TOO_MANY_EVENTS) from None


def _kept_source(db: Session, campaign: m.Campaign, draft_id: str, *, held: bool = False) -> m.AIDraft:
    """The kept draft named - on offer for the run (_on_offer), found by its id and the organisation in one
    query (SR-05): another organisation's, one not approved, not Claude's, of another tier, vector or kind -
    422, naming nothing of it. `held`: read again under the run's hold, and held itself until the copy's
    commit - FOR KEY SHARE on Postgres, so a delete of it (its run's, in Manage) waits (N3491, re-2)."""
    d = m.AIDraft
    found = db.query(d).filter(_on_offer(campaign), d.id == draft_id)
    source = (found.with_for_update(read=True, key_share=True) if held else found).first()
    if source is None or source.content is None:
        raise HTTPException(422, KEPT_NOT_ON_OFFER)
    return source


def _copy_kept(db: Session, campaign: m.Campaign, user: CurrentUser, source: m.AIDraft) -> None:
    """The kept draft copied into the run - never moved: a new draft of its kind, ready, needing this run's
    approval (SR-04), its content, models, usage and events as Claude wrote them, kept from it with the date
    Claude wrote it (its own source's, for a copy of a copy - "kept from <date>", N3118); no call, so no cost.
    Its content passes the output gate as it is now (design call N3494, re-4 - the gate has changed since some
    kept drafts were approved), stored as the gate leaves it; one the gate refuses: 409, nothing stored. In
    one transaction, the run's row held first (N3465), then the source read again and held (gone with its run
    meanwhile: 422 - N3491, re-2), with its audit row; the newest of its kind (drafting.made_at)."""
    try:
        content = gate.check(dict(source.content))
    except gate.GateFailed:
        raise HTTPException(409, KEPT_FAILS_THE_GATE) from None
    _hold_unsent(db, campaign.id, SENT_WHILE_DRAFTING)
    source = _kept_source(db, campaign, source.id, held=True)
    copy = m.AIDraft(
        tenant_id=campaign.tenant_id, campaign_id=campaign.id, kind=source.kind, tier=source.tier,
        vector=source.vector, provider=m.DraftProvider.anthropic, status=m.DraftStatus.ready,
        model_asked=source.model_asked, model_served=source.model_served, usage=list(source.usage or []),
        cost_micro_usd=0, stop_reason=source.stop_reason, content=content,
        events_used=list(source.events_used or []), kept_from_id=source.id,
        kept_from_at=source.kept_from_at or source.created_at,
        created_at=drafting.made_at(db, campaign.id, source.kind), created_by=user.email)
    db.add(copy)
    db.flush()
    _audit(db, campaign.tenant_id, user.email, "draft_sim_run", _draft_audit(copy, "kept"))
    db.commit()


def _write_kinds(db: Session, campaign: m.Campaign, user: CurrentUser, kinds: list[m.DraftKind],
                 body: ss.DraftIn) -> None:
    """The run's drafts of `kinds`, one after the other - the Tier 2 draft only after a ready draft of the
    run's own (design call N3464: the run's own not ready, the answer offers the simulated and kept drafts for
    both, and no second call is paid for). The second refused before anything was sent: its own status and
    headers, its sentence saying the first was written - but the run's own 404 as it is: the run was deleted
    meanwhile, its first draft with it."""
    written: list[drafting.Stored] = []
    for kind in kinds:
        if written and written[-1].outcome.status != drafting.READY:
            return
        try:
            written.append(_write(db, campaign, user, kind, body))
        except HTTPException as refused:
            if not written or refused.status_code == 404:
                raise
            raise HTTPException(refused.status_code, SECOND_NOT_WRITTEN.format(why=refused.detail),
                                headers=refused.headers) from None


@router.post("/runs/{run_id}/draft", response_model=ss.RunOut, responses=_DRAFT_REFUSALS)
def draft_run(tenant_id: str, run_id: str, body: ss.DraftIn, db: Session = Depends(get_db),
              user: CurrentUser = Depends(_MANAGERS)):
    """A draft of the run (R2), synchronous - a call to Claude takes about 10-60 s, and at most K5's 150 s
    deadline (two for a Tier 3 run's two drafts): `use` "claude" (the default) - Claude's, through K's code
    (the caps, the call, the output gate); "simulated" - the labelled simulated draft, asked for by name
    (decision 15); "kept" - a copy of one of the organisation's earlier approved Claude drafts on offer
    (`kept` in the answer; decision 34). `events`: the organisation's events it uses (all of them when none
    are named; CP-24); `kind`: one kind (N3461) - else every kind the run needs now. Each draft stored -
    ready, refused or failed - with its audit row; the answer is the run, its drafts and the kept drafts on
    offer: a draft that is not ready is answered so, and the console offers the simulated draft or a kept
    one. The organisation ticked and with a profile, checked again at each draft (decision 39, CP-09)."""
    enforce_tenant(user, tenant_id)
    campaign, run = find_run(db, tenant_id, run_id)
    if campaign.status != m.CampaignStatus.draft:
        raise HTTPException(409, DRAFTS_BEFORE_SEND.format(status=_value(campaign.status)))
    if not is_ticked(db, tenant_id):
        raise HTTPException(409, NOT_TICKED_TO_DRAFT)
    if newest_profile(db, tenant_id) is None:
        raise HTTPException(409, NO_PROFILE_TO_DRAFT)
    needed = _kinds_needed(db, campaign)
    if not needed:                       # everyone it was made for removed from the roster since (N3213)
        _still_there(db, campaign.id)
        raise HTTPException(409, NOBODY_TO_DRAFT)
    source = _kept_source(db, campaign, body.draft) if body.use == "kept" else None
    kinds = [source.kind] if source is not None else [m.DraftKind(body.kind)] if body.kind else needed
    for kind in kinds:
        if kind not in needed:
            raise HTTPException(409, KIND_NOT_NEEDED.format(label=KIND_LABELS[kind]))
    if body.use != drafting.CLAUDE and _drafting(run):     # Claude's: the caps' own run slot refuses it
        raise HTTPException(409, caps.REFUSALS[caps.RUN_BUSY].sentence)
    if source is not None:
        _copy_kept(db, campaign, user, source)
    else:
        _write_kinds(db, campaign, user, kinds, body)
    db.expire_all()                      # the run's row as it is now (its slot), its drafts as stored
    campaign, run = find_run(db, tenant_id, run_id)
    return _run_out(db, campaign, run)


# --- R2: the approval (SR-04; CP-08) -----------------------------------------------------------------------
def _newest_of_kind(db: Session, campaign: m.Campaign, kind: m.DraftKind) -> m.AIDraft | None:
    """The run's newest draft of `kind` - the one a send takes: of the drafts with content (WRITTEN - a
    refused or failed attempt is none, N3325), by when it was made, then its id (_drafts' order within a
    kind)."""
    d = m.AIDraft
    return (db.query(d).filter(d.tenant_id == campaign.tenant_id, d.campaign_id == campaign.id,
                               d.kind == kind, d.status.in_(WRITTEN))
            .order_by(d.created_at.desc(), d.id.desc()).first())


@router.post("/runs/{run_id}/approve", response_model=ss.RunOut, responses=_APPROVE_REFUSALS)
def approve_draft(tenant_id: str, run_id: str, body: ss.ApproveIn, db: Session = Depends(get_db),
                  user: CurrentUser = Depends(_MANAGERS)):
    """Approve ONE draft of the run - the one named, a ready one, the newest of its kind (SR-04): a send takes
    each kind's newest draft, so a newer one made after an approval makes that kind unapproved again, and an
    older one approved would never be sent - an attempt that came to no draft (refused, failed) is none
    (N3325). Written for the run's vector and its kind's tier, as the send asks it: never an approval the send
    then refuses (N3578). Once, and only before the run is sent: the run's row is held first (N3465) - two
    approvals at once, or an approval and a send or a draft's store, take their turns, and the draft is read
    after it. An approved draft's content never changes (nothing writes it after its store). The managers
    approve - the creator among them (decision 42 (1)); `approved_by` the approver's email; one audit row (who
    approved which draft - CP-08). The answer is the run, each draft with its preview: in our frame, as one
    person of the run will receive it (N3463)."""
    enforce_tenant(user, tenant_id)
    campaign, _ = find_run(db, tenant_id, run_id)
    if campaign.status != m.CampaignStatus.draft:
        raise HTTPException(409, APPROVES_BEFORE_SEND.format(status=_value(campaign.status)))
    _hold_unsent(db, campaign.id, APPROVED_AFTER_SEND)
    d = m.AIDraft
    draft = (db.query(d).filter(d.tenant_id == tenant_id, d.campaign_id == campaign.id, d.id == body.draft)
             .first())
    if draft is None:
        raise HTTPException(422, NOT_THIS_RUNS_DRAFT)
    if draft.status == m.DraftStatus.approved:
        raise HTTPException(409, APPROVED_ALREADY)
    if draft.status != m.DraftStatus.ready or draft.content is None:
        raise HTTPException(409, NOT_READY.format(status=_value(draft.status)))
    if _newest_of_kind(db, campaign, draft.kind).id != draft.id:
        raise HTTPException(409, NOT_THE_NEWEST)
    if not _written_for(draft, campaign):          # only a hand edit parts them (R7); a send would refuse it
        raise HTTPException(409, NOT_FOR_THIS_RUN)
    if not _passes_the_gate(draft.content):
        raise HTTPException(409, FAILS_THE_GATE_TO_APPROVE)
    draft.status, draft.approved_at, draft.approved_by = m.DraftStatus.approved, _now(), user.email
    _audit(db, tenant_id, user.email, "approve_sim_run_draft",
           {"run": campaign.id, "draft": draft.id, "kind": _value(draft.kind),
            "provider": _value(draft.provider), "model_asked": draft.model_asked,
            "model_served": draft.model_served, "rescued": rescued(draft), "kept_from": draft.kept_from_id})
    db.commit()
    campaign, run = find_run(db, tenant_id, run_id)
    return _run_out(db, campaign, run)


@router.post("/runs/{run_id}/send", response_model=ss.RunOut, responses=_SEND_REFUSALS)
def send_run(tenant_id: str, run_id: str, body: ss.SendIn, db: Session = Depends(get_db),
             user: CurrentUser = Depends(_MANAGERS)):
    """Send the run (R3): each person's message in our frame, from the newest approved draft of their kind,
    into the demo inbox - nothing leaves this PC - and the run is running from now on. `drafts`: the approved
    drafts the sender's page showed - what would be sent is exactly those, or it is refused (N3580)."""
    enforce_tenant(user, tenant_id)
    lock_people(db, tenant_id)           # first: whatever it reads after, a roster delete waits for (rf-1)
    campaign, run = find_run(db, tenant_id, run_id)
    if not body.authorized:
        raise HTTPException(422, NOT_AUTHORISED)
    if campaign.status != m.CampaignStatus.draft:
        raise HTTPException(409, SENT_ONCE.format(status=_value(campaign.status)))
    if not is_ticked(db, tenant_id):
        raise HTTPException(409, NOT_TICKED_TO_SEND)
    profile = newest_profile(db, tenant_id)
    if profile is None:
        raise HTTPException(409, NO_PROFILE_TO_SEND)
    people = _people(db, campaign)
    if not people:                       # R1 refuses an empty run; a roster delete can empty it after (N3213)
        _still_there(db, campaign.id)    # ... and the run's own delete empties it too (rf-2)
        raise HTTPException(409, NOBODY_TO_SEND)
    cap = people_cap(db)                 # the cap saved now - lowered since the create, maybe (N3422)
    if len(people) > cap:
        raise HTTPException(409, OVER_THE_CAP_TO_SEND.format(cap=cap, n=len(people)))
    left = [e for _, e in people if not e.active]
    if left:
        raise HTTPException(422, LEFT_TO_SEND.format(names=_names(left)))
    off = [e for _, e in people if not is_reserved_address(e.email)]
    if off:
        raise HTTPException(422, OFF_TO_SEND.format(names=_names(off)))
    tiers = {target.id: effective_tier(campaign.tier, e) for target, e in people}      # at the send
    kinds = {target.id: _kind(campaign.tier, tiers[target.id]) for target, _ in people}
    now = _now()
    claimed = db.execute(update(m.SimRun)
                         .where(m.SimRun.campaign_id == campaign.id, m.SimRun.sent_at.is_(None),
                                m.SimRun.halted_at.is_(None), m.SimRun.completed_at.is_(None))
                         .values(sent_at=now, sent_by=user.email))
    if claimed.rowcount != 1:            # the run's own row says it was sent or ended - meanwhile too (N3213)
        _refused_write(db, campaign.id, sent=SENT_ALREADY, not_sent=ENDED_BEFORE_SENT)
    # the drafts read under the claim (N3465): a draft stored meanwhile is read here - or its store, holding
    # the same row after this commit, finds the run sent; a refusal below rolls the claim back
    # each kind's last draft with content (WRITTEN - N3325): its newest
    newest = {d.kind: d for d in _drafts(db, campaign) if d.status in WRITTEN}
    lacking: dict[m.DraftKind, list[m.Employee]] = {}
    for target, e in people:
        if not _sendable(newest.get(kinds[target.id]), campaign):
            lacking.setdefault(kinds[target.id], []).append(e)
    if lacking:
        raise HTTPException(409, NOT_APPROVED.format(who="; ".join(
            f"{_names(lacking[kind])} ({KIND_LABELS[kind]})" for kind in m.DraftKind if kind in lacking)))
    taken = {kind: newest[kind] for kind in m.DraftKind if kind in kinds.values()}      # the drafts it sends
    if body.drafts is not None and set(body.drafts) != {d.id for d in taken.values()}:
        raise HTTPException(409, NOT_THE_DRAFTS_SHOWN)
    stale = [KIND_LABELS[kind] for kind, d in taken.items() if not _passes_the_gate(d.content)]
    if stale:
        raise HTTPException(409, FAILS_THE_GATE_TO_SEND.format(which="; ".join(stale)))
    managers = _managers(db, tenant_id, [e for target, e in people if tiers[target.id] == 3])
    for target, e in people:
        target.effective_tier = tiers[target.id]
        sent = taken[kinds[target.id]]
        sender = managers[normalise_email(e.manager_email)] if tiers[target.id] == 3 else None
        db.add(m.SimMessage(tenant_id=tenant_id, campaign_id=campaign.id, target_id=target.id,
                            employee_id=e.id, draft_id=sent.id, sent_at=now,
                            **frame(sent.content, e.full_name, profile.sending_domain, sender)))
    _record_sent(db, campaign, [e for _, e in people], now)
    campaign.status = m.CampaignStatus.running
    campaign.created_at = now            # its age counts from its send, not from its create (N3660)
    _audit(db, tenant_id, user.email, "send_sim_run",
           {"run": campaign.id, "people": sorted(e.id for _, e in people),
            "drafts": {kind.value: d.id for kind, d in taken.items()}})
    db.commit()
    return _run_out(db, campaign, run)


def _record_sent(db: Session, campaign: m.Campaign, people: list[m.Employee], at: datetime) -> None:
    """Who was sent the run (Phase 9c, D1): one "sent" event a person at the send, source "simulation" - each
    once, whatever its source (N3112's own check: a person with a send of this campaign on record gets none).
    It scores nothing: a campaign whose only events are sends is ignored (scoring.engine.ignored_campaign)."""
    e = m.InteractionEvent
    had = set(db.scalars(select(e.employee_id).where(e.tenant_id == campaign.tenant_id,
                                                     e.campaign_id == campaign.id,
                                                     e.event_type == m.EventType.sent)))
    db.add_all(m.InteractionEvent(tenant_id=campaign.tenant_id, campaign_id=campaign.id, employee_id=p.id,
                                  event_type=m.EventType.sent, occurred_at=at,
                                  event_metadata={"source": "simulation"})
               for p in people if p.id not in had)


def _row_of(db: Session, run_id: str):
    """The run's own row as it is now (its sent_at) - None when it is gone."""
    return db.execute(select(m.SimRun.sent_at).where(m.SimRun.campaign_id == run_id)).first()


def _still_there(db: Session, run_id: str):
    """The run's own row, read again - or the run's 404 when it is gone: its campaign deleted in Manage
    meanwhile, committed after the request found it (the sixth adversarial check's rf-2) - never a refusal
    that names another cause."""
    row = _row_of(db, run_id)
    if row is None:
        raise HTTPException(404, RUN_NOT_FOUND)
    return row


def _refused_write(db: Session, run_id: str, *, sent: str, not_sent: str):
    """A write of the send or an end that found no row to write: which refusal it is, read again - the run
    gone (404, rf-2), its own row sent (`sent`), or not (`not_sent`)."""
    raise HTTPException(409, sent if _still_there(db, run_id).sent_at is not None else not_sent)


def _end(db: Session, tenant_id: str, run_id: str, user: CurrentUser, ended: m.CampaignStatus,
         refusal: str, action: str) -> ss.RunOut:
    """A running run ended - `ended` halted or completed: its who and when written only while its row says
    it was sent and has not ended (two ends at once never both store; a run whose status Manage's edit set
    to running without a send is never ended, so it can never be sent after an end - N3213), the campaign's
    status, and one audit row (who, when, the run - CP-08). The run's row is held first and the clock read
    after it (design call N3576; the ninth adversarial check's W3): an end that waited for another writer is
    dated when it took effect, not before an event let in meanwhile. The tick is not asked (N3201)."""
    enforce_tenant(user, tenant_id)
    campaign, run = find_run(db, tenant_id, run_id)
    if campaign.status != m.CampaignStatus.running:
        raise HTTPException(409, refusal.format(status=_value(campaign.status)))
    held = db.execute(update(m.SimRun)
                      .where(m.SimRun.campaign_id == campaign.id, m.SimRun.sent_at.is_not(None),
                             m.SimRun.halted_at.is_(None), m.SimRun.completed_at.is_(None))
                      .values(created_by=m.SimRun.created_by).execution_options(synchronize_session=False))
    if held.rowcount != 1:               # the run's own row says it ended, or was never sent - meanwhile too
        _refused_write(db, campaign.id, sent=ENDED_ALREADY, not_sent=NEVER_SENT)
    setattr(run, f"{ended.value}_at", _now())
    setattr(run, f"{ended.value}_by", user.email)
    campaign.status = ended
    _audit(db, tenant_id, user.email, action, {"run": campaign.id})
    db.commit()
    return _run_out(db, campaign, run)


@router.post("/runs/{run_id}/halt", response_model=ss.RunOut, responses=_END_REFUSALS)
def halt_run(tenant_id: str, run_id: str, db: Session = Depends(get_db),
             user: CurrentUser = Depends(_MANAGERS)):
    """The kill switch (R3; 4.5, 4.7, decision 43): a running run halted - it never runs again."""
    return _end(db, tenant_id, run_id, user, m.CampaignStatus.halted, HALTS_WHEN_RUNNING, "halt_sim_run")


@router.post("/runs/{run_id}/complete", response_model=ss.RunOut, responses=_END_REFUSALS)
def complete_run(tenant_id: str, run_id: str, db: Session = Depends(get_db),
                 user: CurrentUser = Depends(_MANAGERS)):
    """A running run completed (R3)."""
    return _end(db, tenant_id, run_id, user, m.CampaignStatus.completed, COMPLETES_WHEN_RUNNING,
                "complete_sim_run")


# --- R3 and R8: the demo inbox - the run's messages, their open and report ----------------------------------
def _first_times(db: Session, campaign: m.Campaign,
                 *kinds: m.EventType) -> dict[tuple[str, m.EventType], datetime]:
    """When each person of the run first had an event of each of `kinds` - {(the person's id, the kind): the
    time} - in one query."""
    e = m.InteractionEvent
    rows = db.execute(select(e.employee_id, e.event_type, func.min(e.occurred_at))
                      .where(e.tenant_id == campaign.tenant_id, e.campaign_id == campaign.id,
                             e.event_type.in_(kinds))
                      .group_by(e.employee_id, e.event_type))
    return {(who, kind): at for who, kind, at in rows}


def _messages(db: Session, campaign: m.Campaign, message_id: str | None = None) -> list[ss.MessageOut]:
    """The run's messages by name - or the one of `message_id`, if it is the run's - as the demo inbox shows
    them (`Message`): two queries, whatever their number."""
    sm, t, e, d = m.SimMessage, m.CampaignTarget, m.Employee, m.AIDraft
    found = (db.query(sm, t.gophish_rid, e.full_name, d.provider, d.kept_from_at)
             .join(t, t.id == sm.target_id).join(e, e.id == sm.employee_id)
             .outerjoin(d, d.id == sm.draft_id)
             .filter(sm.tenant_id == campaign.tenant_id, sm.campaign_id == campaign.id,
                     t.tenant_id == campaign.tenant_id, e.tenant_id == campaign.tenant_id))
    if message_id is not None:
        found = found.filter(sm.id == message_id)
    first = _first_times(db, campaign, m.EventType.opened, m.EventType.reported)
    return [ss.MessageOut(
        id=msg.id, employee_id=msg.employee_id, full_name=full_name, sender_name=msg.sender_name,
        sender_address=msg.sender_address, subject=msg.subject, body=ss.MessageBodyOut(**msg.body),
        link=message_link(rid) if rid else None, simulated=provider == m.DraftProvider.simulated,
        kept_from_at=kept_from_at, sent_at=msg.sent_at,
        opened_at=first.get((msg.employee_id, m.EventType.opened)),
        reported_at=first.get((msg.employee_id, m.EventType.reported)))
        for msg, rid, full_name, provider, kept_from_at in found.order_by(e.full_name, e.id).all()]


@router.get("/runs/{run_id}/messages", response_model=list[ss.MessageOut], responses=_READ_REFUSALS)
def run_messages(tenant_id: str, run_id: str, db: Session = Depends(get_db),
                 user: CurrentUser = Depends(_MANAGERS)):
    """The run's messages as the demo inbox shows them (R3; BD-16), by name - none before the send: each in
    our frame as the send stored it, with its link made here from the landing base and the person's target's
    rid (sim_messages stores no link) - none when the target has no rid (no link that could record - N3214;
    Manage's edit and the link route no longer blank a local run's rids since R7, sim_guards) -, whether the
    simulated provider wrote its draft, and when it was opened and reported (R8), if it was."""
    enforce_tenant(user, tenant_id)
    campaign, _ = find_run(db, tenant_id, run_id)
    return _messages(db, campaign)


def _stand_in(db: Session, tenant_id: str, run_id: str, message_id: str, user: CurrentUser,
              kind: m.EventType, action: str) -> ss.MessageOut:
    """The person's `kind` - opened or reported - recorded for them by a manager (R8): once, whatever its
    source (record_landing_events' `once`), and only while the run is running. That is asked here and again
    by record_landing_events under the hold of the person's row, which may have waited for another writer: an
    end committed meanwhile refuses this one too (None; design calls N3510, N3575). One audit row when it was
    stored (SR-10); a repeat stores nothing, takes no lock and writes no audit row (N3511). The answer is the
    message read again - or the 404 of a run or a message deleted meanwhile."""
    enforce_tenant(user, tenant_id)
    campaign, _ = find_run(db, tenant_id, run_id)
    sm, t = m.SimMessage, m.CampaignTarget
    target = (db.query(t).join(sm, sm.target_id == t.id)
              .filter(sm.tenant_id == tenant_id, sm.campaign_id == campaign.id, sm.id == message_id,
                      t.tenant_id == tenant_id).first())
    if target is None:
        raise HTTPException(404, MESSAGE_NOT_FOUND)
    if campaign.status != m.CampaignStatus.running:
        raise HTTPException(409, RECORDS_WHEN_RUNNING.format(status=_value(campaign.status)))
    if not records_landing(db, campaign.id):       # its own row says it ended, whatever its status (N3210)
        raise HTTPException(409, ENDED_SO_NOT_RECORDED)
    stored = record_landing_events(db, target, [{"type": kind.value}], _now(), source="inbox",
                                   once=(kind.value,))
    if stored is None:                             # ended while this waited for the person's row
        raise HTTPException(409, ENDED_SO_NOT_RECORDED)
    if stored:
        _audit(db, tenant_id, user.email, action,
               {"run": campaign.id, "message": message_id, "event": kind.value})
    db.commit()
    found = _messages(db, campaign, message_id)
    if not found:
        _still_there(db, campaign.id)              # the run gone: its own 404 (rf-2)
        raise HTTPException(404, MESSAGE_NOT_FOUND)
    return found[0]


@router.post("/runs/{run_id}/messages/{message_id}/open", response_model=ss.MessageOut,
             responses=_STAND_IN_REFUSALS)
def open_message(tenant_id: str, run_id: str, message_id: str, body: Optional[ss.NothingIn] = None,
                 db: Session = Depends(get_db), user: CurrentUser = Depends(_MANAGERS)):
    """The demo inbox's Open (R8): the message's person opened it - "opened", once."""
    return _stand_in(db, tenant_id, run_id, message_id, user, m.EventType.opened, "open_sim_message")


@router.post("/runs/{run_id}/messages/{message_id}/report", response_model=ss.MessageOut,
             responses=_STAND_IN_REFUSALS)
def report_message(tenant_id: str, run_id: str, message_id: str, body: Optional[ss.NothingIn] = None,
                   db: Session = Depends(get_db), user: CurrentUser = Depends(_MANAGERS)):
    """The demo inbox's "Report phishing" (R8): the message's person reported it - "reported", once, opened
    before or not."""
    return _stand_in(db, tenant_id, run_id, message_id, user, m.EventType.reported, "report_sim_message")


# --- R9: the live trace -------------------------------------------------------------------------------------
# each time of the trace and the kind whose first event it is
_FIRSTS = {"sent_at": m.EventType.sent, "opened_at": m.EventType.opened, "clicked_at": m.EventType.clicked,
           "field_focus_at": m.EventType.field_focus, "typed_at": m.EventType.typed_no_submit,
           "submitted_at": m.EventType.submitted, "reported_at": m.EventType.reported}


def _events_by_person(db: Session, campaign: m.Campaign) -> dict[str, list[Event]]:
    """The run's events as the engine reads them, by person, the oldest first - of the kinds this version
    knows (M3: another kind's row does not load) - in one query."""
    e = m.InteractionEvent
    rows = db.execute(select(e.employee_id, e.event_type, e.value, e.breached, e.occurred_at)
                      .where(of_tenant(e.tenant_id, campaign.tenant_id), e.campaign_id == campaign.id,
                             m.known_event_kinds())
                      .order_by(e.occurred_at))
    found: dict[str, list[Event]] = {}
    for who, kind, value, breached, at in rows:
        found.setdefault(who, []).append(Event(event_type=_value(kind), value=value, breached=breached,
                                               occurred_at=at))
    return found


def _trace_line(campaign: m.Campaign, target: m.CampaignTarget, person: m.Employee,
                events: list[Event]) -> ss.TracePersonOut:
    """One person's line of the trace from their events of the run, the oldest first. The longest stay is in
    whole seconds, rounded up, so it reads above 10 exactly when the engine scores it as above 10; a stay
    without its seconds is one of 0, as the engine reads it (N3513)."""
    first: dict[str, datetime] = {}
    for e in events:
        first.setdefault(e.event_type, e.occurred_at)
    stays = [e.value or 0 for e in events if e.event_type == m.EventType.dwell.value]
    tier, vector = scored_as(campaign, target, person)
    score = score_campaign(events, CampaignContext(campaign_id=campaign.id, tier=tier, vector=vector,
                                                   campaign_date=campaign.created_at))
    return ss.TracePersonOut(
        employee_id=person.id, full_name=person.full_name,
        **{name: first.get(kind.value) for name, kind in _FIRSTS.items()},
        longest_stay_s=math.ceil(max(stays)) if stays else None,
        compromise_depth=score.compromise_depth, penetration_ratio=score.penetration_ratio)


@router.get("/runs/{run_id}/trace", response_model=ss.TraceOut, responses=_READ_REFUSALS)
def run_trace(tenant_id: str, run_id: str, db: Session = Depends(get_db),
              user: CurrentUser = Depends(_MANAGERS_QUIET)):
    """The run's live trace (R9): each of its people, by name, with what they did so far and how deep it went.
    The run - its status - is read before its events, and no event is stored for a run that ended while it
    waited (N3575): an answer whose status is no longer "running" is the run's last, so a poll stops on it
    (N3514). On SQLite it holds every event the run will have; on Postgres one that was past its last question
    when the end committed may come a moment after it, and shows at the next read."""
    enforce_tenant(user, tenant_id)
    as_of = _now()
    campaign, _ = find_run(db, tenant_id, run_id)
    people = _people(db, campaign)
    events = _events_by_person(db, campaign)
    return ss.TraceOut(run_id=campaign.id, status=_value(campaign.status), as_of=as_of,
                       people=[_trace_line(campaign, t, e, events.get(e.id, [])) for t, e in people])


@router.get("/runs", response_model=list[ss.RunRowOut], responses=_READ_REFUSALS)
def list_runs(tenant_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(_MANAGERS)):
    """The organisation's local runs, the newest first - two queries, whatever their number (audit M7)."""
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    c, r, t = m.Campaign, m.SimRun, m.CampaignTarget
    people = dict(db.query(t.campaign_id, func.count(t.id)).join(r, r.campaign_id == t.campaign_id)
                  .filter(r.tenant_id == tenant_id, of_tenant(t.tenant_id, tenant_id))
                  .group_by(t.campaign_id))
    rows = (db.query(c, r).join(r, r.campaign_id == c.id)
            .filter(r.tenant_id == tenant_id, c.tenant_id == tenant_id)
            .order_by(r.created_at.desc(), c.id.desc()).all())
    return [ss.RunRowOut(id=camp.id, name=camp.name, tier=camp.tier, vector=_value(camp.attack_vector),
                         status=_value(camp.status), people=people.get(camp.id, 0),
                         created_at=run.created_at, sent_at=run.sent_at) for camp, run in rows]


@router.get("/runs/{run_id}", response_model=ss.RunOut, responses=_READ_REFUSALS)
def get_run(tenant_id: str, run_id: str, db: Session = Depends(get_db),
            user: CurrentUser = Depends(_MANAGERS)):
    """One local run (`Run`, as the create answered it)."""
    enforce_tenant(user, tenant_id)
    campaign, run = find_run(db, tenant_id, run_id)
    return _run_out(db, campaign, run)


def _newest_first(events) -> list:
    """The events by date, the newest first and the undated last, then by title and id - sorted here, so the
    order is the same on every engine (Postgres sorts NULLs first in a DESC; N3198)."""
    dated = sorted((e for e in events if e.event_date is not None), key=lambda e: (e.title, e.id))
    dated.sort(key=lambda e: e.event_date, reverse=True)
    undated = sorted((e for e in events if e.event_date is None), key=lambda e: (e.title, e.id))
    return dated + undated


@router.get("/context", response_model=ss.ContextOut, responses=_READ_REFUSALS)
def run_context(tenant_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(_MANAGERS)):
    """What the run's form needs (BD-16, TR-02): whether the super admin ticked the organisation, its newest
    company profile and its events - nothing else of them - and how many people a run may have now."""
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    profile = newest_profile(db, tenant_id)
    ev = m.CompanyEvent
    events = db.execute(select(ev.id, ev.title, ev.event_date).where(ev.tenant_id == tenant_id)).all()
    return ss.ContextOut(
        ticked=is_ticked(db, tenant_id),
        profile=None if profile is None else ss.ContextProfileOut(
            org_name=profile.org_name, industry=profile.industry, locale=profile.locale,
            sending_domain=profile.sending_domain),
        events=[ss.ContextEventOut(id=e.id, title=e.title, event_date=e.event_date)
                for e in _newest_first(events)],
        per_run_cap=people_cap(db))
