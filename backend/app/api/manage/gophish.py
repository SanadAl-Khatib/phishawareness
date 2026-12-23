"""Manage -> Integration -> GoPhish: connection, sync, and the campaign
lifecycle (groups, launch, complete, delete) run from this console."""

from __future__ import annotations

import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api import schemas as s
from app.api.manage.common import _ADMIN, _MANAGE, _allowed_host, _audit, _secrets_set
from app.api.security import CurrentUser, enforce_tenant
from app.config import settings
from app.db import models as m
from app.db.base import NulInText, get_db, give_back
from app.db.maintenance import normalise_email
from app.integrations import gophish_admin as _gpa
from app.integrations import gophish_sync as _gp
from app.integrations import outbound, removed
from app.integrations.recipients import MIXED_GOPHISH_ERROR, is_mixed, linked_campaign, record_recipients
from app.logging_config import one_line
from app.tenancy import lock_roster

log = logging.getLogger(__name__)

router = APIRouter()


# --- GoPhish sync (single front-facing console) --------------------------
# Our backend talks to GoPhish's REST API and pulls campaigns + results into
# this platform, so the org monitors and scores everything from OUR UI.
# READ-ONLY: we list/read only. Creating, launching, or sending a campaign
# stays an explicit action in GoPhish by design (keeps the deception trigger
# separate from the scorer). Submitted-form payloads are never stored.
def _caller(db, t: m.Tenant) -> outbound.Caller:
    """The organisation for a question to its GoPhish, the request's connection given back (be-data-3)."""
    return outbound.before_call(db, t, "gophish_api_key")


def check_gophish_link(db, tenant_id: str, ref: str | None) -> datetime | None:
    """Refuse a manual link to a GoPhish campaign this tenant's own GoPhish
    cannot see (see gophish_admin.link_check). Else when GoPhish launched it,
    for the campaign's date (N3774) - None when it could not be asked, or says
    no time: the next sync dates it."""
    if not ref:
        return None
    from app.integrations import gophish_admin
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    try:
        found = gophish_admin.link_check(_caller(db, t), ref)
    except _gp.GoPhishError as e:
        raise _gp_error(e) from e
    if found.problem:
        raise HTTPException(*found.problem)
    return found.launched


def _gp_error(e: _gp.GoPhishError) -> HTTPException:
    """409 when this tenant has no GoPhish connection it may use (it must
    enter its own), 502 when GoPhish itself failed."""
    if isinstance(e, _gp.GoPhishNotConfigured):
        return HTTPException(409, str(e))
    return HTTPException(502, f"GoPhish: {e}")


KEY_DROPPED = "Enter the API key again: the saved one was for the address before this one, and is gone."


def _gophish_status(db, t) -> s.GoPhishStatusOut:
    [key_set] = _secrets_set(db, t.id, m.Tenant.gophish_api_key)
    return s.GoPhishStatusOut(api_key_set=key_set, verify_tls_override=t.gophish_verify_tls,
                              **_gp.test_connection(_caller(db, t)))


@router.post("/integration/gophish/config", response_model=s.GoPhishStatusOut)
def set_gophish_config(tenant_id: str, body: s.GoPhishConfigIn,
                       db: Session = Depends(get_db), user: CurrentUser = Depends(_ADMIN)):
    """Set the tenant's GoPhish base URL, API key (write-only), and/or its
    own TLS-verification override. Admins only. Returns a fresh connection
    test. An address that leads elsewhere and comes without a key drops the
    saved key: who moves the address never knew it, and it would go there in
    this very test (be-data-10; N3782)."""
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    dropped = False
    if body.base_url is not None:
        bu = body.base_url.strip()
        if any(c.isspace() or not c.isprintable() for c in bu):
            raise HTTPException(400, "base_url holds a space or a line break - enter it without")
        if bu and not bu.lower().startswith(("http://", "https://")):
            raise HTTPException(400, "base_url must be an http(s) URL")
        if bu:          # its name is looked up: no connection is held meanwhile (N3868)
            _allowed_host(bu, outbound.before_call(db, t))
        # another save may have ended meanwhile: what follows is decided on the row as it is now, held until
        # the commit; none of its secrets is read (N3983)
        lock_roster(db, tenant_id)
        db.refresh(t)
        # without an address of its own it asks the server-wide one (gophish_sync.connection)
        before, after = (outbound.origin(url or settings.GOPHISH_API_URL) for url in (t.gophish_base_url, bu))
        if body.api_key is None and before != after:
            [dropped] = _secrets_set(db, tenant_id, m.Tenant.gophish_api_key)
            t.gophish_api_key = None
        t.gophish_base_url = bu or None
    if body.api_key is not None:
        key = body.api_key.strip()
        # one that no header can carry is not saved: the error of its first use quoted it (be-data-8)
        if not (key.isascii() and (key.isprintable() or not key)):
            raise HTTPException(400, "The API key holds a line break or another character that no GoPhish "
                                     "key has - copy it again, in one piece.")
        t.gophish_api_key = key or None
    # verify_tls has no natural "empty" sentinel like the string fields
    # above, so distinguish "omitted" (leave unchanged) from "explicitly
    # sent" (set the override, `null` included) via model_fields_set.
    if "verify_tls" in body.model_fields_set:
        t.gophish_verify_tls = body.verify_tls
    db.flush()          # written: whether a key is set is read from its column, never decrypted (N3752)
    [key_set] = _secrets_set(db, tenant_id, m.Tenant.gophish_api_key)
    _audit(db, tenant_id, user.email, "set_gophish_config",
           {"base_url": t.gophish_base_url, "api_key_set": key_set, "verify_tls": t.gophish_verify_tls,
            **({"api_key_dropped": True} if dropped else {})})
    db.commit()
    db.refresh(t)
    out = _gophish_status(db, t)
    if dropped:
        out.error = KEY_DROPPED
    return out


@router.get("/integration/gophish/status", response_model=s.GoPhishStatusOut)
def gophish_status(tenant_id: str, db: Session = Depends(get_db),
                   user: CurrentUser = Depends(_MANAGE)):
    """Test the GoPhish connection and report reachability + campaign count."""
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    return _gophish_status(db, t)


@router.get("/integration/gophish/campaigns", response_model=list[s.GoPhishCampaignView])
def gophish_campaigns(tenant_id: str, db: Session = Depends(get_db),
                      user: CurrentUser = Depends(_MANAGE)):
    """Live GoPhish campaign list (id, name, status, stats, linked?) for the
    console. Read-only proxy to GoPhish."""
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    try:
        return _gp.list_campaigns_view(_caller(db, t))
    except _gp.GoPhishError as e:
        raise _gp_error(e) from e


@router.post("/integration/gophish/sync", response_model=s.GoPhishSyncResult)
def gophish_sync_now(tenant_id: str, db: Session = Depends(get_db),
                     user: CurrentUser = Depends(_MANAGE)):
    """Pull GoPhish campaigns/results and reconcile into this tenant: link
    campaigns by GoPhish id, create any missing employees, ingest sent/opened/
    clicked/submitted/reported events (metadata only). Recompute afterwards
    to fold them into the scores."""
    enforce_tenant(user, tenant_id)
    try:
        res = _gp.sync_tenant(db, tenant_id)
    except _gp.GoPhishError as e:
        raise _gp_error(e) from e
    return s.GoPhishSyncResult(**res)


# ============================================================
# GoPhish full campaign lifecycle (operator control surface)
# ============================================================
# Our console orchestrates GoPhish's REST API so the org runs everything from
# one UI. We build target GROUPS from our roster and create/launch/schedule/
# complete/delete CAMPAIGNS that reference an email template + landing page +
# sending profile the operator authored INSIDE GoPhish. We never author or
# clone lure/landing content here and never store credentials. Launch is
# authorization-gated and every write is audited.
@router.get("/integration/gophish/templates")
def gophish_templates(tenant_id: str, db: Session = Depends(get_db),
                      user: CurrentUser = Depends(_MANAGE)):
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    try:
        return _gpa.list_templates(_caller(db, t))
    except _gp.GoPhishError as e:
        raise _gp_error(e) from e


@router.get("/integration/gophish/pages")
def gophish_pages(tenant_id: str, db: Session = Depends(get_db),
                  user: CurrentUser = Depends(_MANAGE)):
    """Landing pages authored in GoPhish, with their capture flags so the
    console can warn about password capture."""
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    try:
        return _gpa.list_pages(_caller(db, t))
    except _gp.GoPhishError as e:
        raise _gp_error(e) from e


@router.get("/integration/gophish/smtp")
def gophish_smtp(tenant_id: str, db: Session = Depends(get_db),
                 user: CurrentUser = Depends(_MANAGE)):
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    try:
        return _gpa.list_smtp(_caller(db, t))
    except _gp.GoPhishError as e:
        raise _gp_error(e) from e


@router.get("/integration/gophish/groups")
def gophish_groups(tenant_id: str, db: Session = Depends(get_db),
                   user: CurrentUser = Depends(_MANAGE)):
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    try:
        return _gpa.list_groups(_caller(db, t))
    except _gp.GoPhishError as e:
        raise _gp_error(e) from e


class GroupFromRosterIn(BaseModel):
    name: str
    department: str | None = None
    employee_ids: list[str] | None = None


@router.post("/integration/gophish/groups/from-roster")
def gophish_group_from_roster(tenant_id: str, body: GroupFromRosterIn,
                              db: Session = Depends(get_db),
                              user: CurrentUser = Depends(_MANAGE)):
    """Push a GoPhish target group built from our roster (all, a department,
    or an explicit subset). Idempotent by group name."""
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    q = db.query(m.Employee).filter_by(tenant_id=tenant_id, active=True)   # M6
    if body.employee_ids:
        q = q.filter(m.Employee.id.in_(body.employee_ids))
    elif body.department:
        q = q.filter(m.Employee.department == body.department)
    emps = q.all()
    if not emps:
        raise HTTPException(422, "no matching employees in the roster")
    try:
        res = _gpa.push_group_from_roster(_caller(db, t), body.name.strip(), emps)
    except _gp.GoPhishError as e:
        raise _gp_error(e) from e
    _audit(db, tenant_id, user.email, "gophish_push_group",
           {"name": body.name, "targets": res.get("targets")})
    db.commit()
    return res


class LaunchCampaignIn(BaseModel):
    name: str = Field(max_length=200)       # refused here, not once GoPhish has launched it (N3779)
    template: str            # existing GoPhish email template (by name)
    page: str                # existing GoPhish landing page (by name)
    smtp: str                # existing GoPhish sending profile (by name)
    group: str               # GoPhish target group (by name)
    url: str                 # phishing URL GoPhish substitutes into the lure
    launch_date: str | None = None    # ISO8601; future = scheduled
    send_by_date: str | None = None
    tier: int = 2            # for OUR scoring of the linked campaign
    attack_vector: str = "credential_harvest"
    authorized: bool = False  # explicit operator authorization (required)


# what GoPhish launched and the database did not take (N3694): the launch has gone out either way
LAUNCHED_NOT_RECORDED = ("GoPhish has launched this campaign - its number {id}, Tier {tier}, {vector} - but "
                         "it could not be recorded here. Do not launch it again: an administrator's Sync now "
                         "adds it, with its recipients.")
# a launch GoPhish took - or may have - and did not confirm (N3781): the connection broke off, nothing came in
# time, or what came could not be read
LAUNCH_NOT_CONFIRMED = ("GoPhish did not confirm this launch - Tier {tier}, {vector} -, and it may have "
                        "gone out. Do not launch it again before an administrator's Sync now shows whether "
                        "it did.")
RECIPIENTS_NOT_RECORDED = ("The campaign is recorded here, but its recipients could not be: an "
                           "administrator's Sync now adds them.")
# a sync knows neither the tier nor the vector chosen at the launch, and the campaign is scored by the ones on
# record (Phase 9c, I-b; N3727). Edit in the console's Campaigns page changes them (N3942)
SYNCED_AS = (2, m.AttackVector.credential_harvest)      # what gophish_sync.sync_tenant gives a new one
_CHANGE = "change that to Tier {tier}, {vector} with Edit in Manage > Campaigns"
SYNCED_OTHERWISE = ("Sync now gives it Tier {as_tier}, {as_vector}: " + _CHANGE + " afterwards.")
RECORDED_OTHERWISE = ("This campaign was on record here already, as Tier {as_tier}, {as_vector}: "
                      + _CHANGE + ".")


# GoPhish was set up anew and counts from 1 again (N3960)
NUMBER_WAS_ANOTHERS = ("GoPhish gave this campaign the number {id}, which an older campaign here had: "
                       "{names}. The older one keeps its results and its date, and has no GoPhish number "
                       "now.")


def _unless_as_launched(words: str, recorded: tuple, launched: tuple) -> str | None:
    """`words`, with the tier and the vector on record and those launched - None when they are the same."""
    if recorded == launched:
        return None
    (as_tier, as_vector), (tier, vector) = recorded, launched
    return words.format(as_tier=as_tier, as_vector=as_vector.value, tier=tier, vector=vector.value)


def _not_launched(e: _gp.GoPhishError) -> HTTPException:
    """The answer to a launch that asked GoPhish for one thing while ten calls waited, a safety check or the
    launch itself: nothing went out, and it can be tried again (N3982)."""
    return HTTPException(502, f"This campaign was not launched: {e}")


def _not_confirmed(db: Session, tenant_id: str, actor: CurrentUser, detail: dict, launched: tuple,
                   why: _gp.GoPhishError) -> HTTPException:
    """The answer to a launch that may have gone out: the sentence, once who launched what is on record - in
    the log alone when the database does not take it."""
    tier, vector = launched
    try:
        _audit(db, tenant_id, actor.email, "gophish_launch_campaign",
               {**detail, "gophish_id": None, "confirmed": False, "tier": tier,
                "attack_vector": vector.value})
        db.commit()
    except (SQLAlchemyError, NulInText) as e:
        db.rollback()
        log.error("launch in tenant %s: GoPhish did not confirm a launch - Tier %s, %s, by account %s - "
                  "(%s), which could not be recorded (%s)", tenant_id, tier, vector.value, actor.id,
                  one_line(why), type(e).__name__)
    return HTTPException(502, " ".join(filter(None, [
        LAUNCH_NOT_CONFIRMED.format(tier=tier, vector=vector.value),
        _unless_as_launched(SYNCED_OTHERWISE, SYNCED_AS, launched)])))


def _record_launch(db: Session, tenant_id: str, gid: str, new: m.Campaign, actor: str,
                   detail: dict, launch: dict) -> tuple[str, tuple, str | None]:
    """The campaign GoPhish has just launched - `launch` is its answer - on record: the one linked to it
    already (a sync was the quicker), or `new`, with the launch's audit row, committed before anything that
    depends on its people: its id, the tier and the vector it is on record with, and what to say of its
    number. Dated by its launch, as a sync dates it: the day it goes out, for one planned for later (N3774).
    Under the lock the sync takes for each campaign (tenancy.lock_roster), so the two never make two.

    An older campaign with this number is never the one launched now: GoPhish was set up anew. The number is
    taken off it, as a sync does (N3960)."""
    launched, rids = _gp.launched_at(launch), _gp.rids_of(launch)
    since = launched or m._now()
    lock_roster(db, tenant_id)
    others = _gp.take_number_off(db, tenant_id, gid, since, rids, just_launched=True)
    local = linked_campaign(db, tenant_id, gid)
    if local is None:
        local = new
        db.add(local)
        db.flush()
    for other in others:
        _gp.hand_over(db, other, local, rids, since, actor)
    if launched is not None:
        local.created_at = launched
    local_id, recorded = local.id, (local.tier, local.attack_vector)
    said = NUMBER_WAS_ANOTHERS.format(id=gid, names=", ".join(c.name for c in others)) if others else None
    _audit(db, tenant_id, actor, "gophish_launch_campaign", detail)
    db.commit()
    return local_id, recorded, said


def _record_launched_to(db: Session, tenant_id: str, campaign_id: str, results: list) -> None:
    """The launch's recipients, with the rids GoPhish answers it with: recorded now, so landing-page beacons
    bind from the very first click. The roster is read under the organisation's lock and written before it is
    let go, as the sync does: a person deleted between the two failed the write's foreign key, after GoPhish
    had launched (Phase 9c, H-b; N3694)."""
    sent = {normalise_email(r.get("email") or ""): (str(r["id"]) if r.get("id") else None) for r in results}
    lock_roster(db, tenant_id)
    local = db.query(m.Campaign).filter_by(tenant_id=tenant_id, id=campaign_id).first()
    if local is not None:               # else deleted in Manage since it was recorded
        roster = {e.email: e for e in db.query(m.Employee).filter(
            m.Employee.tenant_id == tenant_id, m.Employee.email.in_(list(sent)))}
        record_recipients(db, local, [(roster[em], rid) for em, rid in sent.items() if em in roster])
    db.commit()


@router.post("/integration/gophish/campaigns/launch")
def gophish_launch_campaign(tenant_id: str, body: LaunchCampaignIn,
                            db: Session = Depends(get_db),
                            user: CurrentUser = Depends(_MANAGE)):
    """Create (launch/schedule) a GoPhish campaign referencing existing
    content, and link it to a local campaign so scoring picks up the results.
    Requires an explicit authorization confirmation. What GoPhish launched
    stays on record: once it has answered, nothing here fails as if it had
    not (N3694)."""
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    if not body.authorized:
        raise HTTPException(422, "authorization confirmation is required to launch a simulation")
    if body.tier not in (1, 2, 3):
        raise HTTPException(422, "tier must be 1, 2 or 3")
    try:
        vec = m.AttackVector(body.attack_vector)
    except ValueError:
        raise HTTPException(422, "invalid attack_vector") from None
    if is_mixed(vec):
        raise HTTPException(422, MIXED_GOPHISH_ERROR)

    t = _caller(db, t)          # its row no more: GoPhish is asked three times below
    # Warn (never block) if the selected landing page captures passwords.
    warning = None
    try:
        pg = next((p for p in _gpa.list_pages(t) if p["name"] == body.page), None)
        if pg and pg.get("capture_passwords"):
            warning = ("The selected GoPhish landing page has 'Capture Passwords' "
                       "enabled. Best practice for awareness testing is to leave it "
                       "OFF; this platform never receives or stores those values.")
    except _gp.GoPhishError as e:
        if e.not_asked:
            raise _not_launched(e) from e
        # never skip the check silently (audit L4); a missing connection
        # stops the launch itself just below
        # GoPhish's own message on one line (N2108)
        log.warning("launch in tenant %s: landing-page check failed: %s", tenant_id, one_line(e))
        warning = ("Could not check the landing page's capture settings in GoPhish "
                   f"({e}). Make sure 'Capture Passwords' is OFF on '{body.page}'.")

    # A group pushed before someone left, or was removed from the staff list,
    # still holds them (M6, N3980): refuse to send them a simulation. A check
    # GoPhish fails is reported, never silent; one it was not asked stops the
    # launch, as above.
    try:
        emails = _gpa.group_emails(t, body.group)
    except _gp.GoPhishError as e:
        if e.not_asked:
            raise _not_launched(e) from e
        emails = None
        log.warning("launch in tenant %s: group check failed: %s", tenant_id, one_line(e))
        warning = " ".join(filter(None, [warning, (
            f"Could not check GoPhish group '{body.group}' for people who have left.")]))
    if emails:
        active = {e.email: e.active for e in db.query(m.Employee.email, m.Employee.active).filter(
            m.Employee.tenant_id == tenant_id, m.Employee.email.in_(list(emails)))}
        left = list(active.values()).count(False)
        taken_off = len(removed.among(db, tenant_id, dict.fromkeys(emails - active.keys())))
        if left or taken_off:
            # a push never brings back who was removed, and may put the whole staff into the group (N3984)
            raise HTTPException(409, " ".join(filter(None, [
                left and (f"{left} people in GoPhish group '{body.group}' have left the organisation. "
                          "Update the group with 'Push group from roster' first."),
                taken_off and (f"{taken_off} address(es) in GoPhish group '{body.group}' were removed from "
                               "the staff list. Take them out of the group in GoPhish, or add them to the "
                               "staff list again.")])))
        give_back(db)           # that question took one again

    launched = (body.tier, vec)
    detail = {"name": body.name, "template": body.template, "page": body.page, "group": body.group,
              "authorized": True, "password_capture_warning": bool(warning)}
    try:
        res = _gpa.create_campaign(t, body.model_dump())
    except _gp.GoPhishError as e:
        if e.may_have_arrived:
            raise _not_confirmed(db, tenant_id, user, detail, launched, e) from e
        raise (_not_launched if e.not_asked else _gp_error)(e) from e

    detail["gophish_id"] = gid = str(res["id"])
    new = m.Campaign(tenant_id=tenant_id, name=body.name, tier=body.tier, attack_vector=vec,
                     status=m.CampaignStatus.running, external_ref=gid)
    try:
        local_id, recorded, number = _record_launch(db, tenant_id, gid, new, user.email, detail, res)
    except (SQLAlchemyError, NulInText) as e:
        db.rollback()
        # no audit row was written: who launched it, and as what, is in this line alone
        log.error("launch in tenant %s: GoPhish launched campaign %s - Tier %s, %s, by account %s - which "
                  "could not be recorded (%s)", tenant_id, one_line(gid), body.tier, vec.value, user.id,
                  type(e).__name__)
        raise HTTPException(503, " ".join(filter(None, [
            LAUNCHED_NOT_RECORDED.format(id=gid, tier=body.tier, vector=vec.value),
            _unless_as_launched(SYNCED_OTHERWISE, SYNCED_AS, launched)]))) from e
    warning = " ".join(filter(None, [
        warning, number, _unless_as_launched(RECORDED_OTHERWISE, recorded, launched)])) or None
    try:
        _record_launched_to(db, tenant_id, local_id, res.get("results") or [])
    except (SQLAlchemyError, NulInText) as e:
        db.rollback()
        log.warning("launch in tenant %s: the recipients of GoPhish campaign %s could not be recorded (%s)",
                    tenant_id, one_line(gid), type(e).__name__)
        warning = " ".join(filter(None, [warning, RECIPIENTS_NOT_RECORDED]))
    return {"gophish_id": gid, "local_campaign_id": local_id,
            "status": res.get("status"), "warning": warning}


def _linked_gophish_campaign(db, tenant_id: str, gophish_id: str) -> m.Campaign:
    """This tenant's campaign linked to that GoPhish id. Complete/delete act
    only on those - never on whatever id the caller names (audit C4) - and
    this is checked before GoPhish is asked anything."""
    c = None
    if gophish_id.isascii() and gophish_id.isdigit():     # GoPhish ids are integers
        c = db.query(m.Campaign).filter_by(tenant_id=tenant_id,
                                           external_ref=gophish_id).first()
    if c is None:
        raise HTTPException(404, "This GoPhish campaign is not linked to this organisation "
                                 "- run Sync first.")
    return c


@router.post("/integration/gophish/campaigns/{gophish_id}/complete")
def gophish_complete_campaign(tenant_id: str, gophish_id: str,
                              db: Session = Depends(get_db),
                              user: CurrentUser = Depends(_MANAGE)):
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    local = _linked_gophish_campaign(db, tenant_id, gophish_id)
    try:
        res = _gpa.complete_campaign(_caller(db, t), gophish_id)
    except _gp.GoPhishError as e:
        raise _gp_error(e) from e
    _audit(db, tenant_id, user.email, "gophish_complete_campaign",
           {"gophish_id": gophish_id, "campaign_id": local.id})
    db.commit()
    return res


@router.delete("/integration/gophish/campaigns/{gophish_id}")
def gophish_delete_campaign(tenant_id: str, gophish_id: str,
                            db: Session = Depends(get_db),
                            user: CurrentUser = Depends(_ADMIN)):
    """Delete a campaign in GoPhish. Admins only (destructive)."""
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    local = _linked_gophish_campaign(db, tenant_id, gophish_id)
    try:
        res = _gpa.delete_campaign(_caller(db, t), gophish_id)
    except _gp.GoPhishError as e:
        raise _gp_error(e) from e
    _audit(db, tenant_id, user.email, "gophish_delete_campaign",
           {"gophish_id": gophish_id, "campaign_id": local.id})
    db.commit()
    return {"deleted": gophish_id, "gophish": res}
