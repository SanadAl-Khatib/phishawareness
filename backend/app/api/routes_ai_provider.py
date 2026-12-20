"""The AI provider - the super administrator's screen for the install's Claude key (Phase 9c, area K: K3-K4's
status and save, K7's Test and Sample draft - PLAN_PHASE9C_BUILD.md sections 5.3, 5.6).

Install-wide, as Organisations is (routes_organisations.py): `/api/v1/ai-provider`, super admin only - never
in api/manage/, whose one router is an organisation's (`/api/v1/tenants/{tenant_id}/manage`, TR-21, N3117).
Its audit rows are install-wide (tenant_id NULL) and go through api/manage/common.py's `_audit`. Every
request is the console's: a session past its second step, a state change by cookie with the session's CSRF
value (security._authenticate).

The status (GET) never decrypts the key: whether it is set is read from what its column stores
(`type_coerce`, as Manage -> Integration's secrets - integration._secrets_set, N3050), every other field
from the row's own columns - so the screen opens while the key cannot be read with this server's
ENCRYPTION_KEY - and the organisations ticked by their id and name alone (loading a Tenant row decrypts its
six secrets, N2984).

The save (PUT) is the whole form. The model and the caps need the two-step session alone; a new key or a
change of the organisations allowed needs the saver's own authenticator code too (decision 45 (1), N3105 - a
step-up, as Sign-in countries' save: a session left open or stolen cannot send the prompts elsewhere or
widen who may draft). Each change is on the record, never the key. Every refusal of the body comes before
the code, so a refused save leaves the code unused; a wrong code counts on the saver's account. No call to
Claude on save (decision 12 (1)) and no mail: nothing waits outside the transaction. A new key saved, or
another model, starts Claude's breaker again (breaker.reset - K-f-4, N3372; K-g-3, N3409): a wrong key's
three 401s, or three 404s for a model the key's organisation is not offered, opened it, and the corrected
key's or model's Test is not refused for five minutes by them; no other save touches it.

The removal (POST /key/remove) empties the key's column with the remover's fresh code too, writing it by the
row's id: nothing reads the key it removes.

The Test call (POST /test, K7) and the sample draft (POST /sample, K7 - decision 38's smoke call, N3104) are
calls to Claude, made through the caps' one entry point (caps.guarded - the switch, the key read first, the
breaker, one draft and its worst case reserved, an install call slot, the connection given back, the
settle): each counts like a draft. With the two-step session alone, no code (5.6). A call refused before
anything left this PC (the caps' refusals; no key, a key this server cannot read, the environment, every
worker busy - N3377) is answered as a refusal, and nothing is stored or recorded. A call that left is
answered whatever it came to: the Test's last test stored and recorded ("key tested", CP-07); the sample
stores nothing but the day's counts and its record. `ms` is the route's own stopwatch around the call.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import String, and_, delete, func, select, text, type_coerce, update
from sqlalchemy.orm import Session

from app.accounts import sessions
from app.ai import breaker, caps, claude, drafting, errors, provider, simulated, smoke
from app.api import ai_schemas as a
from app.api import two_step
from app.api.manage.common import _audit
from app.api.security import CurrentUser, require_roles
from app.config import settings
from app.db import models as m
from app.db.base import get_db

router = APIRouter(prefix="/api/v1/ai-provider", tags=["ai-provider"])

_SUPER_ADMIN = require_roles()        # super_admin only

AT_SAVE = "ai_provider"               # the step-up's `at`: a save with a new key or changed organisations
AT_REMOVE = "ai_provider_key_removal"     # ... and the key's removal
SAVE_LOCK_KEY = 7_154_302_983         # next to app.accounts.setup's: "the AI provider's save" (Postgres)

CODE_NEEDED = ("A new key, or a change of the organisations allowed, needs the code your authenticator app "
               "shows now. Nothing was saved.")
KEY_REFUSED = {
    provider.SPACES: ("A Claude API key holds no spaces, line breaks or other invisible characters - copy it "
                      "again from the Console. Nothing was saved."),
    provider.NOT_AN_API_KEY: ("This is not an API key - create one under API keys in the Console. "
                              "Nothing was saved."),                        # the plan's sentence (SR-11)
    provider.MALFORMED: ("This is not a Claude API key: one starts with sk-ant-api and two digits and a "
                         "dash, or with sk-ant-usr-, then 80 to 300 letters, digits, dashes or underscores. "
                         "Copy it again from the Console. Nothing was saved."),    # both forms (K-h, N3452)
}
PUBLISHED_KEY = ("This server's ENCRYPTION_KEY is a value published with PhishAwareness, so anyone with a "
                 "copy of its database could read a key saved now. Give this install its own keys "
                 "(backend/scripts/make_local_secrets.py - Start-PhishAwareness.bat runs it) and start it "
                 "again, then save the key. Nothing was saved.")
NOT_AN_ORGANISATION = "An organisation in the list does not exist. Nothing was saved."
NO_KEY = "There is no key to remove."

_CODED_REFUSALS = {
    403: {"model": a.ErrorOrStepRefused,
          "description": "Not the super administrator, or no CSRF value with a cookie (`detail` only) - or "
                         "the code is not right (`wrong_code`): nothing was done."},
    429: {"model": a.ErrorOrStepRefused,
          "description": "Too many attempts from this address (`detail` only) - or too many wrong codes for "
                         "YOUR account (`locked`, with `until`): nothing was checked or saved."},
}
_SAVE_REFUSALS = {
    **a.refusals(401, 503), **_CODED_REFUSALS,
    409: {"model": a.ErrorOut,
          "description": "A new key while this server's ENCRYPTION_KEY is a value published with "
                         "PhishAwareness: nothing was saved, and the code was not used."},
    422: {"description": "Not a model offered, a cap out of its bounds or not a whole number, an "
                         "organisation that does not exist or is listed twice, a key not in the API key's "
                         "form (never quoted back), or no code where the save needs one: nothing was saved, "
                         "and no code was used."},
}
_REMOVE_REFUSALS = {
    **a.refusals(401, 503), **_CODED_REFUSALS,
    409: {"model": a.ErrorOut, "description": "No key is set: nothing to remove, and the code was not used."},
    422: {"description": "No code (missing or empty): nothing removed, nothing counted."},
}
_CALL_REFUSALS = {                    # K7: a call refused before anything left this PC - nothing done
    **a.refusals(401, 403),
    409: {"model": a.ErrorOut,
          "description": "No key is set, or the saved key cannot be read with this server's key - enter it "
                         "again; or this call's worst case alone is more than the daily dollar cap: nothing "
                         "was sent, reserved or stored."},
    422: {"description": "A body that is not as described: nothing was sent."},
    429: {"model": a.ErrorOut,
          "description": "The daily draft cap or dollar cap (Retry-After: to midnight UTC, or 30 s while a "
                         "call in flight holds the room), or two calls to Claude in flight (Retry-After 30): "
                         "nothing was sent, reserved or stored."},
    503: {"model": a.ErrorOut,
          "description": "Calls to Claude are off on this server (AI_DRAFTS), the breaker is open "
                         "(Retry-After: its seconds left), the environment sets ANTHROPIC_CUSTOM_HEADERS, or "
                         "every worker that calls Claude was busy: nothing was sent, reserved or stored."},
}
# a call refused before anything left this PC with one of errors.py's own kinds (N3377)
_NOT_SENT_STATUS = {errors.NO_KEY: 409, errors.KEY_UNREADABLE: 409, errors.ENVIRONMENT: 503, errors.BUSY: 503}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _monotonic() -> float:
    """The calls' stopwatch (K7's `ms`)."""
    return time.monotonic()


def _ms_since(started: float) -> int:
    return int((_monotonic() - started) * 1000)


def _not_sent(refusal) -> HTTPException:
    """A call refused before anything left this PC, as the route answers it: a refusal of the caps by its own
    status, sentence and headers; one of errors.py's kinds by _NOT_SENT_STATUS and its sentence."""
    if isinstance(refusal, caps.Refused):
        return HTTPException(refusal.status, refusal.message, headers=refusal.headers or None)
    return HTTPException(_NOT_SENT_STATUS.get(refusal.kind, 503), refusal.message)


def _key_stored():
    """Whether the key's column holds a value - read from what it stores, never decrypted (a value this
    server cannot read is a key set; crypto.encrypt passes None and "" through, so a key not set is
    either)."""
    stored = type_coerce(m.AIProvider.api_key, String())
    return and_(stored.is_not(None), stored != "")


def _status(db: Session) -> a.AIProviderOut:
    """The install's AI provider as its screen shows it, read now (N3108's UTC day for today's counts).
    No row yet: no key, the defaults, nobody."""
    p = m.AIProvider
    row = db.execute(select(
        _key_stored().label("key_set"), p.provider, p.key_set_at, p.key_set_by,
        p.model, p.per_run_cap, p.daily_draft_cap, p.daily_cost_cap_cents, p.last_test_at, p.last_test_ok,
        p.last_test_ms, p.last_test_model, p.last_test_detail, p.updated_at, p.updated_by,
    ).where(p.id == m.AI_PROVIDER_ROW)).first()
    t = m.Tenant
    ticked = db.execute(select(t.id, t.name).join(m.AIProviderTenant, m.AIProviderTenant.tenant_id == t.id)
                        .order_by(func.lower(t.name), t.id)).all()
    now = _now()
    day = provider.utc_day(now)
    counts = db.execute(select(m.AIDay.drafts, m.AIDay.cost_micro_usd, m.AIDay.reserved_micro_usd)
                        .where(m.AIDay.day == day)).first()
    form = (dict(provider.DEFAULTS) if row is None else
            {"model": row.model, **{name: getattr(row, name) for name in provider.CAPS}})
    tested = None if row is None else (row.last_test_at, row.last_test_ok, row.last_test_ms,
                                       row.last_test_model, row.last_test_detail)
    return a.AIProviderOut(
        provider=m.AIProviderKind.anthropic.value if row is None else m.AIProviderKind(row.provider).value,
        key_set=row is not None and bool(row.key_set),
        key_set_at=None if row is None else row.key_set_at,
        key_set_by=None if row is None else row.key_set_by,
        models=[a.AIModelOut(id=model, name=name) for model, name in provider.MODELS], **form,
        ticked=[a.TickedOut(id=tid, name=name) for tid, name in ticked],
        # K7 records the five together; one missing (a hand edit) is no Test rather than a failed screen
        last_test=None if tested is None or None in tested else a.LastTestOut(
            at=tested[0], ok=tested[1], ms=tested[2], model=tested[3], status=tested[4]),
        today=a.TodayOut(day=day, drafts=counts.drafts if counts else 0,
                         cost_micro_usd=counts.cost_micro_usd if counts else 0,
                         reserved_micro_usd=counts.reserved_micro_usd if counts else 0),
        drafts_off=not provider.drafts_on(), breaker_open=breaker.is_open(now),
        updated_at=None if row is None else row.updated_at,
        updated_by=None if row is None else row.updated_by)


@router.get("", response_model=a.AIProviderOut, responses=a.refusals(401, 403))
def get_ai_provider(db: Session = Depends(get_db), user: CurrentUser = Depends(_SUPER_ADMIN)):
    """The install's AI provider: whether a key is set (never the key, nor any part of it), when and by whom;
    the model and the models offered; the caps; the organisations allowed; the last Test; today's (UTC)
    drafts, settled cost and reserved worst cases; whether AI_DRAFTS is off and the breaker open; who saved
    it last. Opens while the key cannot be read with this server's ENCRYPTION_KEY. The super administrator
    only."""
    return _status(db)


def _one_save_at_a_time(db: Session) -> None:
    """One save of the AI provider at a time, whoever saves: two super administrators' first saves would
    both make the one row (its id is fixed - SR-12), and both tick the same organisation. SQLite: the
    saver's own row's no-op update (sessions.lock_person) has taken the database's write lock already.
    Postgres: a transaction advisory lock, as setup's (app/accounts/setup.py)."""
    if db.get_bind().dialect.name != "sqlite":
        db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": SAVE_LOCK_KEY})


def _ticked_ids(db: Session) -> set[str]:
    return set(db.execute(select(m.AIProviderTenant.tenant_id)).scalars())


def _write(db: Session, body: a.AIProviderIn, key: str | None, ticks: set[str], actor: str,
           now: datetime) -> bool:
    """The save's writes, under its locks, with what is stored read again there: each change set and on
    the record (tenant_id NULL - an install-wide action); nothing when nothing changed. The row is made by
    the first save that changes anything - the organisations too: it says who saved the form last. Whether
    it changed the model or the key (the breaker's start again - K-f-4, K-g-3)."""
    row = db.get(m.AIProvider, m.AI_PROVIDER_ROW)             # its key is deferred: never loaded here
    old = (dict(provider.DEFAULTS) if row is None else
           {"model": row.model, **{name: getattr(row, name) for name in provider.CAPS}})
    new = {"model": body.model, **{name: getattr(body, name) for name in provider.CAPS}}
    before = _ticked_ids(db)
    replaced = key is not None and bool(db.execute(
        select(_key_stored()).where(m.AIProvider.id == m.AI_PROVIDER_ROW)).scalar())
    if old == new and ticks == before and key is None:
        return False
    if row is None:
        row = m.AIProvider(id=m.AI_PROVIDER_ROW, **old)
        db.add(row)
    if new["model"] != old["model"]:
        row.model = new["model"]
        _audit(db, None, actor, "ai_model_changed", {"old": old["model"], "new": new["model"]})
    caps_old, caps_new = ({name: form[name] for name in provider.CAPS} for form in (old, new))
    if caps_new != caps_old:
        for name, value in caps_new.items():
            setattr(row, name, value)
        _audit(db, None, actor, "ai_caps_changed", {"old": caps_old, "new": caps_new})
    if ticks != before:
        if before - ticks:
            db.execute(delete(m.AIProviderTenant).where(
                m.AIProviderTenant.tenant_id.in_(sorted(before - ticks))))
        db.add_all(m.AIProviderTenant(tenant_id=tid, ticked_at=now, ticked_by=actor)
                   for tid in sorted(ticks - before))
        _audit(db, None, actor, "ai_organisations_changed", {"old": sorted(before), "new": sorted(ticks)})
    if key is not None:
        row.api_key = key                     # an assignment: the old key is never read (SR-12)
        row.key_set_at, row.key_set_by = now, actor
        _audit(db, None, actor, "ai_key_set", {"replaced": replaced})
    row.updated_at, row.updated_by = now, actor
    return key is not None or new["model"] != old["model"]


@router.put("", response_model=a.AIProviderOut, responses=_SAVE_REFUSALS)
def save_ai_provider(body: a.AIProviderIn, db: Session = Depends(get_db),
                     user: CurrentUser = Depends(_SUPER_ADMIN)):
    """Save the AI provider's form: the model, the caps, the organisations allowed and - optionally - a new
    key (write-only: never sent back; null or empty keeps the key there is). `code`: the code YOUR
    authenticator shows now - needed for a new key or a change of the organisations allowed (a wrong one
    counts on your account), not for the model or the caps. A key is accepted only in the API key's form
    (`sk-ant-api`, two digits, `-`, 80-300 of [A-Za-z0-9_-]), and not while this server's ENCRYPTION_KEY is
    a published value. Refused: nothing saved, the code not used. The super administrator only."""
    key = body.key or None                                     # blank keeps the key there is (N3164)
    if key is not None:
        problem = provider.key_problem(key)
        if problem is not None:
            raise HTTPException(422, KEY_REFUSED[problem])     # never quoting it (SR-11)
        if "ENCRYPTION_KEY" in settings.published_keys():
            raise HTTPException(409, PUBLISHED_KEY)
    ticks = set(body.tenant_ids)
    known = set(db.execute(select(m.Tenant.id).where(m.Tenant.id.in_(ticks))).scalars()) if ticks else set()
    if known != ticks:
        raise HTTPException(422, NOT_AN_ORGANISATION)          # by id alone: no Tenant row loaded (N2984)
    now = _now()
    refusal, restart = None, False
    with two_step.short_wait(db):                              # a busy database: 503, nothing done
        sessions.lock_person(db, user.id)                      # the saver's row first (sessions' order)
        _one_save_at_a_time(db)
        changes = []                                           # what asks for the code (N3105)
        if key is not None:
            changes.append("key")
        if ticks != _ticked_ids(db):                           # read again under the locks
            changes.append("organisations")
        if changes:
            if not body.code:
                raise HTTPException(422, CODE_NEEDED)          # nothing typed: nothing checked or counted
            refusal, _ = two_step.step_up(db, user, body.code, AT_SAVE, changes=changes)
        if refusal is None:
            restart = _write(db, body, key, ticks, user.email, now)
    db.commit()                                                # a counted miss stays counted
    if refusal is not None:
        raise two_step.refuse(refusal)
    if restart:
        breaker.reset()        # the old key's or model's failures are not the new one's (N3372, N3409)
    return _status(db)


@router.post("/key/remove", response_model=a.AIProviderOut, responses=_REMOVE_REFUSALS)
def remove_ai_key(body: a.AIKeyRemoveIn, db: Session = Depends(get_db),
                  user: CurrentUser = Depends(_SUPER_ADMIN)):
    """Remove the install's Claude key. `code`: the code YOUR authenticator shows now (a wrong one counts on
    your account). No key set: refused, the code not used. The key is written empty by the row's id, never
    read - one this server cannot decrypt is removed like any. The model, the caps and the organisations
    allowed stay. The super administrator only."""
    now = _now()
    refusal = None
    with two_step.short_wait(db):                              # a busy database: 503, nothing done
        sessions.lock_person(db, user.id)                      # the remover's row first (sessions' order)
        _one_save_at_a_time(db)
        if not db.execute(select(_key_stored()).where(m.AIProvider.id == m.AI_PROVIDER_ROW)).scalar():
            raise HTTPException(409, NO_KEY)
        refusal, _ = two_step.step_up(db, user, body.code, AT_REMOVE)
        if refusal is None:
            db.execute(update(m.AIProvider).where(m.AIProvider.id == m.AI_PROVIDER_ROW).values(
                api_key=None, key_set_at=None, key_set_by=None, updated_at=now, updated_by=user.email))
            _audit(db, None, user.email, "ai_key_removed")
    db.commit()                                                # a counted miss stays counted
    if refusal is not None:
        raise two_step.refuse(refusal)
    return _status(db)


# --- K7: the Test call and the sample draft ----------------------------------------------------------------
@router.post("/test", response_model=a.AIKeyTestOut, responses=_CALL_REFUSALS)
def key_test(body: a.AIKeyTestIn, db: Session = Depends(get_db),
             user: CurrentUser = Depends(_SUPER_ADMIN)):
    """Test the saved key: one tiny call to Claude with the saved model (16 max_tokens, one user message -
    nothing else); any answer passes, a stop at max_tokens included. Counted in the caps like a draft. The
    answer: whether Claude answered, how long the call took, the model and the status word ("ok", or the
    failure's kind) - stored as the last test and on the record ("key tested"), never the key or the API's
    text. A call refused before anything was sent (the switch, the breaker, a cap, two calls in flight, no
    key, a key this server cannot read) is answered as a refusal: nothing stored. Never sent again by this
    endpoint beyond the client's one retry. The super administrator only."""
    model = drafting.model_saved(db)
    request = smoke.key_test_request(model)
    started = _monotonic()
    try:
        caps.guarded(db, caps.size_of(request), max_tokens=smoke.TEST_MAX_TOKENS, fallback=False,
                     work=lambda key, on_end: claude.call(key, request, on_end=on_end),
                     spent=lambda called: caps.Spent.of_called(called, model_asked=model))
        ok, status = True, smoke.OK
    except caps.Refused as refused:
        raise _not_sent(refused) from None
    except errors.AIError as failed:                           # settled by its kind already (caps.guarded)
        if not failed.sent:
            raise _not_sent(failed) from None
        ok, status = False, failed.kind
    ms = _ms_since(started)
    db.execute(update(m.AIProvider).where(m.AIProvider.id == m.AI_PROVIDER_ROW).values(
        last_test_at=_now(), last_test_ok=ok, last_test_ms=ms, last_test_model=model,
        last_test_detail=status))
    _audit(db, None, user.email, "ai_key_tested", {"model": model, "ok": ok, "ms": ms, "status": status})
    db.commit()
    return a.AIKeyTestOut(ok=ok, ms=ms, model=model, status=status)


@router.post("/sample", response_model=a.AISampleOut, responses=_CALL_REFUSALS)
def sample_draft(body: a.AISampleIn, db: Session = Depends(get_db),
                 user: CurrentUser = Depends(_SUPER_ADMIN)):
    """One sample draft on a fixed made-up context (a fictional organisation and event - smoke.SAMPLE) through
    the client's own draft code (the answer's schema, effort low, the fallback), with the saved model or the
    one named (`model`). Counted in the caps like a draft. The answer: the gated draft (none when Claude's was
    not ready), the model asked and the one that served, the usage per attempt, the estimated cost, the time,
    the stop reason, the refusal's category, the failure's kind. `use` "simulated": the simulated provider's
    draft instead, labelled "Simulated - not written by Claude" (nothing read, reserved or sent - also while
    calls to Claude are off), asked no model: `model_asked` null, a `model` given let be (K-g-4). Stores
    nothing but the day's counts and its record ("sample drafted"). A call refused before anything was sent is
    answered as a refusal. The super administrator only."""
    simulated_use = body.use == drafting.SIMULATED
    model = None if simulated_use else body.model or drafting.model_saved(db)
    built = smoke.sample_prompt()
    started = _monotonic()
    if simulated_use:
        outcome = drafting.produce(built, use=drafting.SIMULATED)
    else:
        try:
            outcome = caps.guarded(db, built, work=lambda key, on_end: drafting.produce(
                built, use=drafting.CLAUDE, key=key, model=model, on_end=on_end))
        except (caps.Refused, errors.AIError) as refused:
            raise _not_sent(refused) from None
        if outcome.error is not None and not outcome.error.sent:
            raise _not_sent(outcome.error)                     # every worker busy: settled, given back
    ms = _ms_since(started)
    asked = outcome.model_asked or model
    _audit(db, None, user.email, "ai_sample_drafted", {
        "provider": outcome.provider, "model_asked": asked, "model_served": outcome.model_served,
        "status": outcome.status, "cost_micro_usd": outcome.cost_micro_usd, "ms": ms,
        "error_kind": outcome.error_kind, "refusal_category": outcome.refusal_category})
    db.commit()
    return a.AISampleOut(
        provider=outcome.provider, model_asked=asked, model_served=outcome.model_served,
        draft=None if outcome.content is None else a.DraftOut(**outcome.content),
        usage=[a.AIUsageOut(type=u["type"], model=u["model"], input_tokens=u["input_tokens"],
                            output_tokens=u["output_tokens"]) for u in outcome.usage],
        cost_micro_usd=outcome.cost_micro_usd, ms=ms, stop_reason=outcome.stop_reason,
        refusal_category=outcome.refusal_category, error_kind=outcome.error_kind,
        label=simulated.LABEL if outcome.provider == simulated.PROVIDER else None)
