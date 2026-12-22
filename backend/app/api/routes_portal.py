"""
Portal-facing API - the read/write surface the separate Awareness &
Remediation Portal uses to sync with PhishAwareness over REST.

The remediation portal is an independent service (its own database, its own
employee logins). It authenticates here with a per-tenant SERVICE TOKEN
(header X-Portal-Token, see require_portal_token below) scoped to exactly
this router's endpoints - not the full operator/admin JWT the human
console uses. Previously the portal held a real operator/admin login and
authenticated the same way a human does, which meant a leaked portal
credential carried the full operator blast radius (campaign launch, roster,
user management), not just this narrow signal surface. It then:
  * pulls each employee's HRS / band and how many of their campaigns they
    engaged with - clicked or deeper - all as the last recompute stored
    them (to decide remediation),
  * pushes a baseline risk FLOOR after onboarding (new hire -> Moderate),
  * raises / clears the "needs in-person awareness" mark when a user is
    stuck High/Critical for too long (which the org's ticketing system
    then picks up),
  * reports a high-risk event on an employee's portal sign-in, which
    PhishAwareness words and mails to the organisation's administrators
    (Phase 7a, N12 - at most one per employee and kind an hour - a country
    kind: per where its network is - and ALERTS_A_DAY per organisation a
    day, the two country kinds COUNTRY_ALERTS_A_DAY of their own).

It never adds anyone to the roster (Phase 5c, audit H3: the old
`POST .../employees/ensure` created a record for any address the portal's
sign-up was given - roster pollution); the roster comes from the console,
CSV import and the directory syncs only.

Everything here is metadata and scoring signals only - no lure content and
no credentials ever cross this boundary. Tenant scoping is structural: the
token IS that tenant's own token, resolved from the tenant_id in the path,
so there is no separate enforce_tenant() check to make (unlike the
human-facing JWT routes, where one token can legitimately name a different
tenant_id than the one in the URL and must be checked).
"""
from __future__ import annotations

import hmac
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal, get_args

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import delete, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, defer
from sqlalchemy.orm.exc import StaleDataError

from app.accounts import sessions, sign_in_watch, trusted_countries
from app.countries import UNKNOWN, is_code
from app.crypto import CryptoError, EncryptedSecret
from app.db import models as m
from app.db.base import get_db
from app.db.maintenance import normalise_email
from app.logging_config import get_logger
from app.mail import mailer, templates
from app.scoring.persist import persist_scores
from app.scoring.service import score_tenant_from_db
from app.timeutil import as_utc

router = APIRouter(prefix="/api/v1/tenants/{tenant_id}/portal", tags=["portal"])

# Audit-log actor for every write this router makes: a fixed, recognisable
# machine identity, matching the "gophish-webhook" / "landing-beacon"
# convention already used by the other machine-to-machine endpoints.
_SERVICE_ACTOR = "portal-service"

log = get_logger(__name__)


# every secret column of the organisation but the portal's token - the token check decrypts none of them
# (N2984); read from the model, so a secret column added later is left out too
_NOT_THE_TOKEN = tuple(getattr(m.Tenant, column.name) for column in m.Tenant.__table__.columns
                       if isinstance(column.type, EncryptedSecret) and column.name != "portal_service_token")
_WRONG_TOKEN = "invalid or missing portal service token"
UNREADABLE_TOKEN_LOG_EVERY = timedelta(hours=1)    # the warning of a token it cannot read, per organisation
_unreadable_lock = threading.Lock()
_unreadable: dict[str, list] = {}       # organisation id -> [when its warning was last said, calls left out]


def _token_unreadable(tenant_id: str, why: str) -> None:
    """The warning of a portal call refused because the organisation's own
    token cannot be read (N2987) - said at once, then at most once an
    UNREADABLE_TOKEN_LOG_EVERY per organisation, with how many of its calls
    were left out since its last line (N3040): a portal syncs every few
    minutes, several calls a run, each one refused until the token is put
    right, and each would say it again. The codebase's rule for a line that
    would come back (upkeep._failed, trusted_countries._unchecked): the look
    and the note one step under a lock, as the server's thread pool runs
    calls at once. Kept by each process; only an organisation on record
    whose token cannot be read is ever noted, so the record grows no larger
    than the organisations. Its id, the count and `why` - the CryptoError's
    own message (the second review's R2): a value saved under another key,
    or a key setting that holds no Fernet key (then no secret can be read
    at all, and the line says so rather than that the key may have
    changed); crypto's messages name a setting, never a value - never a
    token."""
    now = sessions._now()
    with _unreadable_lock:
        seen = _unreadable.get(tenant_id)
        if seen is not None and now - seen[0] < UNREADABLE_TOKEN_LOG_EVERY:
            seen[1] += 1
            return
        left_out = seen[1] if seen is not None else 0
        _unreadable[tenant_id] = [now, 0]
    more = f" - {left_out} more such calls since the last such line" if left_out else ""
    log.warning("a portal call for organisation %s was refused as a wrong token is: its portal service "
                "token cannot be read (%s) - list the old key in ENCRYPTION_OLD_KEYS, or generate a new "
                "token (Manage -> Integration) and enter it in the portal's Settings%s", tenant_id, why, more)


def require_portal_token(
    tenant_id: str, db: Session = Depends(get_db),
    x_portal_token: str | None = Header(default=None),
) -> m.Tenant:
    """Authenticate the portal's automation calls via this tenant's own
    service token instead of a human operator/admin JWT. Returns the
    resolved Tenant so handlers don't need a second lookup. The token is
    compared as bytes (review S4): a header may carry any byte, and
    compare_digest refuses str with letters beyond ASCII - a wrong token is
    a 401, never a 500.

    Of the organisation's secrets only the token is decrypted (N2984): the
    other five are deferred - no handler here reads one, and one that did
    would still get it as it is read - so one this server cannot read
    (another ENCRYPTION_KEY) no longer fails every call of the portal. The
    token itself unreadable: refused as a wrong token is, and logged - at
    most once an hour per organisation (_token_unreadable, N3040).

    They stay deferred only while the returned row is not expired: a
    rollback expires it, and a read of any of its attributes after one -
    even its name - loads the row whole, every secret decrypted: a
    CryptoError for one this server cannot read (the second review's R3).
    No handler reads it after a rollback (the throttled alert and summary
    answer at once) - keep it so."""
    try:
        tenant = (db.query(m.Tenant).options(*(defer(column) for column in _NOT_THE_TOKEN))
                  .filter_by(id=tenant_id).first())
    except CryptoError as unreadable:
        _token_unreadable(tenant_id, str(unreadable))
        raise HTTPException(401, _WRONG_TOKEN) from None
    if tenant is None:
        raise HTTPException(404, "tenant not found")
    token = tenant.portal_service_token
    if not token or not x_portal_token or not hmac.compare_digest(
            token.encode("utf-8", "surrogateescape"), x_portal_token.encode("utf-8", "surrogateescape")):
        raise HTTPException(401, _WRONG_TOKEN)
    return tenant


def _audit(db, tenant_id, action, detail=None):
    db.add(m.AuditLog(tenant_id=tenant_id, actor=_SERVICE_ACTOR, action=action, detail=detail))


def _sl(e):
    v = getattr(e, "seniority_level", None)
    return v.value if hasattr(v, "value") else v


def _signal(db, tenant_id: str, e) -> dict:
    """The single employee 'signal' object the portal reads back: current
    score plus the two portal-written marks. HRS/band and the two counts of
    campaigns come from the cached score row - as the last recompute stored
    them, all of one moment (0 / Low before the first campaign is scored)."""
    row = (db.query(m.EmployeeScoreRow)
           .filter_by(tenant_id=tenant_id, employee_id=e.id).first())
    tenant = db.get(m.Tenant, tenant_id)      # the session's identity map: one query a list
    return {
        "employee_id": e.id,
        "email": e.email,
        # the portal's password rule "not the organisation's name" (5c review RF15)
        "organisation": tenant.name if tenant is not None else None,
        "full_name": e.full_name,
        "department": e.department,
        "job_title": e.job_title,
        "seniority_level": _sl(e),
        "hrs": row.hrs if row else 0.0,
        "hrs_band": row.hrs_band if row else "Low",
        "susceptibility_index": row.susceptibility_index if row else 0.0,
        "org_risk": row.org_risk if row else 0.0,
        "campaigns_scored": row.campaigns_scored if row else 0,
        # of them, those engaged with - clicked or deeper: a rise while High / Critical is the portal's
        # fresh failure - a report or an open alone is none, though campaigns_scored counts it (N2920;
        # GATE1_PHASE9B.md 6.1). Counted at the last recompute, with the scores - the same moment as
        # campaigns_scored and the band (N2926: counted from the events when served, an engagement not yet
        # in the scores went into the portal's kept count unseen). null in a row stored before it was
        # counted, until the next recompute: the portal then goes by campaigns_scored (N2921)
        "campaigns_engaged": row.campaigns_engaged if row else 0,
        "risk_floor": e.risk_floor,
        "needs_inperson_awareness": bool(e.needs_inperson_awareness),
        # False once the person left (M6): their score is no longer kept, so
        # the portal must not read the 0 / Low above as "safe"
        "active": bool(e.active),
        "inperson_reason": e.inperson_reason,
        "inperson_since": e.inperson_since.isoformat() if e.inperson_since else None,
    }


# --- request bodies ------------------------------------------------------
class RiskFloorIn(BaseModel):
    # null clears the floor; otherwise 0..100 (portal sends ~35 for Moderate)
    value: float | None = Field(default=None, ge=0, le=100)


class InPersonFlagIn(BaseModel):
    on: bool
    reason: str | None = Field(default=None, max_length=300)


def _person(db, tenant_id: str, employee_id: str) -> m.Employee:
    """The person of the organisation, as they are now (read again when this session holds them already: a
    commit expires nothing) - 404 when there is none."""
    e = db.query(m.Employee).populate_existing().filter_by(tenant_id=tenant_id, id=employee_id).first()
    if not e:
        raise HTTPException(404, "employee not found")
    return e


def _written(db) -> None:
    """The write about a person committed - or their 404 and nothing kept, when the roster's delete of them
    ended since they were read: the write found no row (Phase 9c, F-d; N3529's rule for a campaign's edit)."""
    try:
        db.commit()
    except StaleDataError:
        db.rollback()
        raise HTTPException(404, "employee not found") from None


def _employee_by_email(db, tenant_id: str, email: str):
    """The roster record for a (normalised) email - the portal's join key."""
    return db.query(m.Employee).filter_by(tenant_id=tenant_id, email=email).first()


# --- read: current signals ----------------------------------------------
@router.get("/employees")
def portal_list_employees(tenant_id: str, db: Session = Depends(get_db),
                          tenant: m.Tenant = Depends(require_portal_token)):
    """Every employee's current score + portal marks. The portal's periodic
    pull to decide who needs remediation."""
    emps = db.query(m.Employee).filter_by(tenant_id=tenant_id, active=True).all()   # M6
    return [_signal(db, tenant_id, e) for e in emps]


@router.get("/employees/by-email")
def portal_employee_by_email(tenant_id: str, email: str = Query(...),
                             db: Session = Depends(get_db),
                             tenant: m.Tenant = Depends(require_portal_token)):
    """One employee's signal, looked up by email (the portal's join key)."""
    e = _employee_by_email(db, tenant_id, normalise_email(email))
    if not e:
        raise HTTPException(404, "employee not found")
    return _signal(db, tenant_id, e)


# --- write: baseline risk floor -----------------------------------------
@router.post("/employees/{employee_id}/risk-floor")
def portal_set_risk_floor(tenant_id: str, employee_id: str, body: RiskFloorIn,
                          db: Session = Depends(get_db),
                          tenant: m.Tenant = Depends(require_portal_token)):
    """Set (or clear, value=null) an employee's baseline HRS floor. The floor
    only ever RAISES a score and is superseded once real behaviour scores
    higher. Re-folds the tenant's cached scores so the console shows it now.
    Someone the roster's delete removes meanwhile is not found, as one never
    there - before the floor is written, or before the answer is read (F-d)."""
    e = _person(db, tenant_id, employee_id)
    e.risk_floor = body.value
    _audit(db, tenant_id, "portal_set_risk_floor",
           {"employee_id": employee_id, "value": body.value})
    _written(db)
    # re-fold the floor into the cached scores (score_tenant_from_db applies it). Its read moment comes after
    # the floor's commit (N3080): scores read later - another writer's, stored first - hold the floor, and
    # persist_scores leaves them; the answer is the person's stored row either way
    read_at = m._now()
    emp_scores, camp_scores = score_tenant_from_db(db, tenant_id)
    persist_scores(db, tenant_id, emp_scores, camp_scores, read_at=read_at)
    return _signal(db, tenant_id, _person(db, tenant_id, employee_id))


# --- write: in-person awareness mark ------------------------------------
@router.post("/employees/{employee_id}/inperson-flag")
def portal_set_inperson_flag(tenant_id: str, employee_id: str,
                             body: InPersonFlagIn,
                             db: Session = Depends(get_db),
                             tenant: m.Tenant = Depends(require_portal_token)):
    """Raise or clear the 'needs in-person security awareness' mark. Set when
    a user is stuck High/Critical past the org's tolerance; the portal also
    raises an external ticket. `inperson_since` is stamped on first raise and
    preserved until cleared, so 'how long flagged' is measurable. Someone
    deleted meanwhile is not found, as at the floor's write."""
    e = _person(db, tenant_id, employee_id)
    if body.on:
        e.needs_inperson_awareness = True
        e.inperson_reason = body.reason
        if e.inperson_since is None:
            e.inperson_since = datetime.now(timezone.utc)
    else:
        e.needs_inperson_awareness = False
        e.inperson_reason = None
        e.inperson_since = None
    _audit(db, tenant_id, "portal_set_inperson_flag",
           {"employee_id": employee_id, "on": body.on, "reason": body.reason})
    _written(db)
    return _signal(db, tenant_id, _person(db, tenant_id, employee_id))


# --- write: a high-risk event on an employee's portal sign-in (Phase 7a, N12) --------
# Q2's five - sign_in_watch.HIGH_RISK: 7a's contract with the portal (its test reads this line)
EmployeeAlertKind = Literal["copied_device", "code_lock", "different_browser", "network_code_failed",
                            "wasnt_me"]
# ... and Phase 7b's two, taken before the portal sends them (N194, N341, N347)
CountryAlertKind = Literal["outside_country", "blocked_country"]
AlertKind = Literal[EmployeeAlertKind, CountryAlertKind]          # the closed list: all seven
COUNTRY_KINDS = get_args(CountryAlertKind)
EMPLOYEE_ALERTS = {
    "copied_device": "An employee's portal sign-in used a device cookie copied from another browser",
    "code_lock": "Code checks for an employee's portal sign-in were locked after too many wrong codes",
    "different_browser": "An employee's portal sign-in was used from another browser and was ended",
    "network_code_failed": ("Wrong codes were typed for an employee's portal sign-in from a new network "
                            "- it was ended"),
    "wasnt_me": "An employee said a portal sign-in wasn't them",
    "outside_country": ("An employee signed in to the portal from outside the countries the organisation "
                        "trusts"),
    "blocked_country": ("An employee's portal sign-in was stopped: it came from outside the countries the "
                        "organisation trusts"),
}
EMPLOYEE_BLOCKED_FACT = ("What to do", "if the employee really is there, you can allow it: on the portal's "
                         "admin pages, open Activity - the choice is on this sign-in's entry.")
ALERT_ACTION = "portal_security_alert"
ALERT_EVERY = timedelta(hours=1)         # per organisation, employee and kind (a country kind's: and place)
ALERTS_A_DAY = 50                        # per organisation: a stolen service token cannot flood admins
COUNTRY_ALERTS_A_DAY = 100               # the two country kinds' own day (FX2): the rare kinds keep theirs
HOUR, DAY = "hour", "day"                # why one is throttled (FX2): told within the hour; the day spent
NOT_ON_ROSTER = "No active employee with that address is on this organisation's roster."
ROSTER_CODE = "not_on_roster"            # the one refusal the portal gives an alert up for (review PY1)
NOT_SENT = "The administrators could not be emailed just now - try again later."


class SecurityAlertIn(BaseModel):
    """A high-risk event on an employee's portal sign-in: what, whose (their
    address), from which browser and network (the portal's own words for
    them), and when - the portal may tell it late, and its clock may run
    ahead of this one: a time still to come here is told as now (it is only
    shown)."""
    kind: AlertKind
    email: str = Field(max_length=200)
    browser: str | None = Field(default=None, max_length=60)
    network: str | None = Field(default=None, max_length=50)
    at: datetime | None = None
    country: str | None = Field(default=None, max_length=7, description=(
        "outside_country and blocked_country only - and required there (Phase 7b): where the registries' "
        "files place the network, a two-letter code (of the names table or not - N424) or \"unknown\"."))
    second: str | None = Field(default=None, max_length=2, description=(
        "outside_country and blocked_country only: where the lookup service places the network, when it was "
        "asked and answered - a two-letter code (Phase 7b, N205)."))

    @model_validator(mode="after")
    def _where(self) -> "SecurityAlertIn":
        if self.kind not in COUNTRY_KINDS:
            if self.country is not None or self.second is not None:
                raise ValueError("country and second go with outside_country and blocked_country only")
            return self
        if not is_code(self.country) and self.country != UNKNOWN:
            raise ValueError('country: a two-letter code, or "unknown"')
        if self.second is not None and not is_code(self.second):
            raise ValueError("second: a two-letter code")
        return self


class SecurityAlertOut(BaseModel):
    """`sent` to `admins` administrators - or `throttled`: not sent, and
    `why` (Phase 7b, FX2): "hour" - this employee and kind (a country kind:
    from the same place by both sources) within the hour, the administrators
    heard of it; "day" - the organisation's day budget of these kinds is
    spent (the two country kinds have one of their own), nobody heard of
    it. Either way the portal is done with it."""
    status: Literal["sent", "throttled"]
    admins: int
    why: Literal["hour", "day"] | None = None


def _lock_organisation(db, tenant_id: str) -> None:
    """One alert decision per organisation at a time - the organisation's lock
    as every roster writer takes it (tenancy.lock_roster, review DB2):
    Postgres - its row FOR NO KEY UPDATE, which the inserts of the
    organisation's rows that check their foreign key do not wait for (FOR
    UPDATE made them all wait); SQLite - a no-op UPDATE of `name` takes the
    write lock as the first write (never of the primary key: SQLite would
    run the foreign key scans of every table that references tenants).
    lock_roster's two statements - as there (N3539), the row's id selected,
    never the row (N2985, as FX60's upkeep._lock_organisation): loading the
    row decrypts the organisation's secret columns, and one this server
    cannot read (another ENCRYPTION_KEY) failed the portal's alert and
    summary (500)."""
    if db.get_bind().dialect.name == "sqlite":
        db.execute(update(m.Tenant).where(m.Tenant.id == tenant_id).values(name=m.Tenant.name)
                   .execution_options(synchronize_session=False))
    db.execute(select(m.Tenant.id).where(m.Tenant.id == tenant_id).with_for_update(key_share=True))


def _throttled(db, tenant_id: str, email: str, kind: str, now: datetime, where: dict) -> str | None:
    """Why the alert is not sent - HOUR: one about this employee and kind
    went within ALERT_EVERY (a country kind's: from the same place, `where`
    - its `country` and `second`; Phase 7b, FX2, N423 (a)); DAY: the
    organisation's day budget of its kinds is spent - ALERTS_A_DAY for Q2's
    five, COUNTRY_ALERTS_A_DAY of their own for the two country kinds (N423
    (b)); None: it is sent. The hour is asked first: the administrators
    heard of it, whatever the day. The record of what was sent is the audit
    log."""
    a = m.AuditLog
    sent = db.execute(select(a.detail, a.created_at).where(
        a.tenant_id == tenant_id, a.action == ALERT_ACTION, a.created_at > now - timedelta(days=1))
        .order_by(a.created_at.desc()).limit(ALERTS_A_DAY + COUNTRY_ALERTS_A_DAY)).all()
    for detail, at in sent:
        d = detail or {}
        if (d.get("email") == email and d.get("kind") == kind and as_utc(at) > now - ALERT_EVERY
                and all(d.get(key) == value for key, value in where.items())):
            return HOUR
    country = kind in COUNTRY_KINDS
    spent = sum(1 for detail, _ in sent if ((detail or {}).get("kind") in COUNTRY_KINDS) == country)
    return DAY if spent >= (COUNTRY_ALERTS_A_DAY if country else ALERTS_A_DAY) else None


def _employee_admins(db, tenant_id: str) -> list[str]:
    """Who is told (N13, N22): the organisation's active organisation
    administrators - the active super administrator when there is none."""
    u = m.User
    told = list(db.execute(select(u.email).where(
        u.tenant_id == tenant_id, u.role == m.UserRole.org_admin, u.status == m.UserStatus.active)
        .order_by(u.email)).scalars())
    return told or list(db.execute(select(u.email).where(
        u.role == m.UserRole.super_admin, u.status == m.UserStatus.active).order_by(u.email)).scalars())


@router.post("/security-alerts", response_model=SecurityAlertOut, response_model_exclude_none=True,
             responses={
    422: {"description": "Not one of the seven kinds, a value too long, or where the network is "
                         "(`country`, `second`) missing or wrong for a country kind or given for another - "
                         "or, with the code "
                         "`not_on_roster` (the one refusal the portal gives an alert up for), no active "
                         "employee with that address on this organisation's roster. Nothing sent."},
    503: {"description": "None of the administrators could be emailed - nothing on the record: try again."}})
def portal_security_alert(tenant_id: str, body: SecurityAlertIn, db: Session = Depends(get_db),
                          tenant: m.Tenant = Depends(require_portal_token)):
    """A high-risk event on an employee's portal sign-in (Phase 7a, N12; Q2's
    five kinds, and Phase 7b's two country kinds with where the network is -
    N341): PhishAwareness words it and tells the organisation's active
    administrators - no link. At most one per employee and kind an hour (a
    country kind: per place) and ALERTS_A_DAY per organisation a day (the
    two country kinds: COUNTRY_ALERTS_A_DAY of their own - FX2): more is
    `throttled`, with why - not sent, not on the record. The emails go before the answer, once the record is
    committed (N127): `sent` when any administrator got it; none could be
    emailed - off the record again, 503, and the portal tries again."""
    now = sessions._now()
    at = min(as_utc(body.at), now) if body.at is not None else now
    email = normalise_email(body.email)
    employee = _employee_by_email(db, tenant_id, email)
    if employee is None or not employee.active:
        return JSONResponse(status_code=422, content={"detail": NOT_ON_ROSTER, "code": ROSTER_CODE})
    _lock_organisation(db, tenant_id)
    # Phase 7b (N341): where it was - a country kind's throttle goes by it too (FX2, N423)
    where = {"country": body.country, "second": body.second} if body.kind in COUNTRY_KINDS else {}
    why = _throttled(db, tenant_id, email, body.kind, now, where)
    if why is not None:
        # nothing of `tenant` after this rollback: it expired the row, and a read would load it whole -
        # every secret decrypted, one this server cannot read a CryptoError, a 500 for a throttled alert (R3)
        db.rollback()
        log.warning("portal security alert (%s) for organisation %s throttled: %s", body.kind, tenant_id,
                    "one went within the hour" if why == HOUR else "the day's budget of its kinds is spent")
        return {"status": "throttled", "admins": 0, "why": why}
    admins = _employee_admins(db, tenant_id)
    facts = [("Employee", email), ("Organisation", tenant.name)]
    if body.kind in COUNTRY_KINDS:                       # and what is trusted
        trusted = trusted_countries.stored(db, tenant_id).countries
        facts += [*sign_in_watch.from_facts(body.country, body.second),             # IPinfo's credit (FX35)
                  *([("Trusted countries", sign_in_watch.trusted_words(trusted))] if trusted else [])]
    facts += [("Browser", body.browser or "unknown"), ("Network", body.network or "unknown"),
              ("When", f"{at:%Y-%m-%d %H:%M} UTC")]
    if body.kind == "blocked_country":
        facts.append(EMPLOYEE_BLOCKED_FACT)
    mails = [templates.employee_alert(to, headline=EMPLOYEE_ALERTS[body.kind], facts=facts) for to in admins]
    record = m.AuditLog(id=str(uuid.uuid4()), tenant_id=tenant_id, actor=_SERVICE_ACTOR, action=ALERT_ACTION,
                        created_at=now, detail={"email": email, "kind": body.kind, "browser": body.browser,
                                                "network": body.network, "at": at.isoformat(),
                                                "admins": len(admins), **where})
    db.add(record)
    db.commit()           # on the record first (nothing is mailed for what rolls back) - and the lock let go
    went = _mailed(mails)
    if mails and not went:
        _off_the_record(db, record.id, tenant_id, body.kind)
        raise HTTPException(503, NOT_SENT)
    return {"status": "sent", "admins": went}


def _mailed(mails, what: str = "portal security alert") -> int:
    """Each administrator's alert (or summary - `what`), sent now - it counts
    as sent only once it is (N127). How many went; one the mail server
    refused is logged, and the next one goes."""
    went = 0
    for mail in mails:
        try:
            mailer.send(mail)
        except Exception as exc:       # deliberate: one refusal must not keep the others from hearing it
            log.warning("%s to %s not sent: %s: %s", what, mailer.mask(mail.to), type(exc).__name__, exc)
        else:
            went += 1
    return went


def _off_the_record(db, record_id: str, tenant_id: str, kind: str, what: str = "portal security alert",
                    then: str = "a try within the hour is throttled") -> None:
    """None of the administrators got the alert (or summary - `what`): it
    comes off the record (the throttle reads it), in a short write of its
    own, so the portal's next try is sent. Should that write fail, the log
    says what follows (`then`)."""
    try:
        db.execute(delete(m.AuditLog).where(m.AuditLog.id == record_id))
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        log.error("%s (%s) for organisation %s reached no administrator and stays on the record - taking it "
                  "off failed (%s): %s", what, kind, tenant_id, exc, then)
        return
    log.warning("%s (%s) for organisation %s reached no administrator - off the record, the portal tries "
                "again", what, kind, tenant_id)


# --- write: the portal's daily summary for its administrators (Phase 7b, N200; Q4 = A) ---------------
SUMMARY_ACTION = "portal_review_summary"     # the organisation's record of the day: the claim (N346's)
SUMMARY_EVERY = timedelta(hours=23)          # once a day, whichever of the portal's processes says it
SUMMARY_MAX = 100_000                        # the numbers' bound: numbers and flags only, no words
NOT_ASKED_MAX = 10 * SUMMARY_MAX             # the lookup's misses: the portal sends at most this (P5, N429)
PORTAL_NO_COUNTRY_DATA = ("The portal has no country data. Its sign-ins are not checked by country until it "
                          "has some: Alert and Block do nothing there now. Ask the operator of the portal's "
                          "server to check the download of the registries' file.")
PORTAL_NO_LOOKUP_SERVICE = ("The lookup service is ticked in the sign-in countries setting, but the portal "
                            "has none set up: the portal's sign-ins are checked with the registry files "
                            "only. Ask the operator of the portal's server to set it up "
                            "(PORTAL_COUNTRY_LOOKUP and its key).")                       # FX22, N439


def portal_not_asked(times: int) -> str:
    """At the bound the portal sends the bound: "at least" (P5, N429)."""
    count = f"at least {times}" if times >= NOT_ASKED_MAX else str(times)
    return (f"The portal's lookup service could not be asked {count} {'time' if times == 1 else 'times'} "
            "yesterday - those sign-ins and signed-in sessions were checked with the registry files only.")


class PortalSummaryIn(BaseModel):
    """What is new on the portal's Activity page since its last summary, and
    the portal's own lines (Phase 7b, N200, N184, N208) - numbers and flags
    only: every word of the email is this server's. `entries`: the new
    employee entries; `high`: how many of them are high risk; `employees`:
    about how many employees they are about; `no_country_data`: the portal
    has no country data while the organisation's check is on; `not_asked`:
    how often the portal's own lookup service could not be asked
    yesterday; `no_lookup_service`: the lookup service is ticked while the
    portal has none set up (FX22 - the portal sends it only when true)."""
    model_config = ConfigDict(extra="forbid")
    entries: int = Field(default=0, ge=0, le=SUMMARY_MAX, strict=True)
    high: int = Field(default=0, ge=0, le=SUMMARY_MAX, strict=True)
    employees: int = Field(default=0, ge=0, le=SUMMARY_MAX, strict=True)
    no_country_data: bool = Field(default=False, strict=True)
    not_asked: int = Field(default=0, ge=0, le=NOT_ASKED_MAX, strict=True)
    no_lookup_service: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def _numbers(self) -> "PortalSummaryIn":
        some = self.entries > 0
        if self.high > self.entries or self.employees > self.entries or some != (self.employees > 0):
            raise ValueError("high and employees: at most the entries - and entries are about an employee")
        if not (self.entries or self.no_country_data or self.not_asked or self.no_lookup_service):
            raise ValueError("nothing to say")
        return self


class PortalSummaryOut(BaseModel):
    """`sent` to `admins` administrators - or `throttled`: the organisation's
    summary was said within the day already (another of the portal's
    processes): not sent, not on the record."""
    status: Literal["sent", "throttled"]
    admins: int


def _said_today(db, tenant_id: str, now: datetime) -> bool:
    """Is the organisation's summary on the record within SUMMARY_EVERY? (Under
    its lock: of two at once the second waits, then finds the first.)"""
    a = m.AuditLog
    return db.execute(select(a.id).where(a.tenant_id == tenant_id, a.action == SUMMARY_ACTION,
                                         a.created_at > now - SUMMARY_EVERY).limit(1)).first() is not None


@router.post("/review-summary", response_model=PortalSummaryOut, responses={
    422: {"description": "Not the portal's numbers and flags: a value out of range, a word where a number "
                         "or a flag goes, a field it does not know, or nothing to say. Nothing sent."},
    503: {"description": "None of the administrators could be emailed - nothing on the record: the portal "
                         "tries again."}})
def portal_review_summary(tenant_id: str, body: PortalSummaryIn, db: Session = Depends(get_db),
                          tenant: m.Tenant = Depends(require_portal_token)):
    """The portal's daily summary for the organisation's administrators
    (Phase 7b, N200; Q4 = A): the portal does not know them (N83), so it
    sends its numbers here and PhishAwareness words ONE email per
    administrator - the organisation's name, how many employee entries wait
    on the portal's Activity page, the portal's own lines (no country data
    there; its lookup's misses yesterday) - with no link, to the organisation's active
    organisation administrators (the active super administrator(s) when it
    has none). Once a day per organisation (its record of the day, under the
    organisation's lock): more is `throttled`. The record is committed
    first, the emails go before the answer; none could be emailed - off the
    record again, 503, and the portal tries again (N127)."""
    now = sessions._now()
    _lock_organisation(db, tenant_id)
    if _said_today(db, tenant_id, now):
        # nothing of `tenant` after this rollback: it expired the row, and a read would load it whole -
        # every secret decrypted, one this server cannot read a CryptoError, a 500 for a throttled one (R3)
        db.rollback()
        return {"status": "throttled", "admins": 0}
    admins = _employee_admins(db, tenant_id)
    notes = [*([PORTAL_NO_COUNTRY_DATA] if body.no_country_data else []),
             *([PORTAL_NO_LOOKUP_SERVICE] if body.no_lookup_service else []),
             *([portal_not_asked(body.not_asked)] if body.not_asked else [])]
    mails = [templates.portal_review_summary(to, organisation=tenant.name, entries=body.entries,
                                             employees=body.employees, high=body.high, notes=notes)
             for to in admins]
    said = {**body.model_dump(), "admins": len(admins)}
    record = m.AuditLog(id=str(uuid.uuid4()), tenant_id=tenant_id, actor=_SERVICE_ACTOR,
                        action=SUMMARY_ACTION, created_at=now, detail=said)
    db.add(record)
    db.commit()           # on the record first (nothing is mailed for what rolls back) - and the lock let go
    went = _mailed(mails, "portal review summary")
    if mails and not went:
        _off_the_record(db, record.id, tenant_id, "daily", "portal review summary",
                        "the next try today is throttled")
        raise HTTPException(503, NOT_SENT)
    return {"status": "sent", "admins": went}


# --- read: the organisation's trusted countries, for the portal's own checks (Phase 7b, N194) --------
class PortalSignInCountriesOut(BaseModel):
    """The organisation's trusted countries as it saved them (Phase 7b, N194,
    N340) - Off, with no countries, time zone or tick, when it has none. The
    portal applies its own install switch (SIGN_IN_COUNTRIES, N196) and its
    own country data; it reads this at every upkeep run (5 minutes)."""
    mode: Literal["off", "alert", "block"]
    countries: list[str]
    time_zone: str | None = None
    second_source: bool = Field(default=False, description=(
        "Also ask the lookup service (N209) - where the portal has one set up of its own."))


@router.get("/sign-in-countries", response_model=PortalSignInCountriesOut,
            responses={404: {"description": "No such organisation."}})
def portal_sign_in_countries(tenant_id: str, db: Session = Depends(get_db),
                             tenant: m.Tenant = Depends(require_portal_token)):
    """The organisation's setting, for the portal's own checks of its
    employees' and administrators' sign-ins (Phase 7b, N194). The read is
    noted - when the portal last read it (FX18, N501): the setting page and
    the daily summary say it; a busy database skips the note, never the read."""
    setting = trusted_countries.stored(db, tenant.id)
    trusted_countries.note_portal_read(db, tenant.id, setting, sessions._now())
    return {"mode": setting.mode, "countries": list(setting.countries), "time_zone": setting.time_zone,
            "second_source": setting.second_source}
