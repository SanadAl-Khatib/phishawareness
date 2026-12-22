"""
Scoring service: turns stored events (synthetic or DB) into scores by
calling the pure engine. Keeps the engine free of I/O concerns.
"""

from __future__ import annotations

import threading
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import String, func, select, type_coerce

from app.config import settings
from app.db.narrowed import of_tenant
from app.integrations.recipients import concrete_vector, effective_tier, is_mixed
from app.logging_config import get_logger, one_line
from app.scoring.engine import (
    CampaignContext,
    CampaignScore,
    EmployeeScore,
    Event,
    Ignored,
    cut_short,
    ignored_campaign,
    lift_to_floor,
    score_campaign,
    score_employee,
)
from app.scoring.explanation import Explanation, explain
from app.timeutil import as_utc

# the backend's log stream (review S56c-5's rule) - not Python's last-resort handler (N3013)
log = get_logger(__name__)

VALID_AGGREGATIONS = ("average", "peak", "blend")

# An organisation whose events hold kinds this version does not know (M3, N3012): said at most this often.
UNKNOWN_SAID_EVERY = timedelta(days=1)
_unknown_lock = threading.Lock()
_unknown_said: dict[str, datetime] = {}      # organisation -> when its unknown kinds were last said


def _agg() -> str:
    """The server default HRS_AGGREGATION. A value that isn't one of the
    three is reported and the documented default used - it used to be
    passed on unchecked, behind a catch-all that fell back to a different
    default (audit L4)."""
    agg = (settings.HRS_AGGREGATION or "").strip().lower()
    if agg not in VALID_AGGREGATIONS:
        log.warning("HRS_AGGREGATION=%r is not one of %s; using 'blend'",
                    settings.HRS_AGGREGATION, ", ".join(VALID_AGGREGATIONS))
        return "blend"
    return agg


def _alpha() -> float:
    alpha = float(settings.HRS_BLEND_ALPHA)
    if not 0.0 <= alpha <= 1.0:
        log.warning("HRS_BLEND_ALPHA=%s is outside 0..1; clamped", alpha)
        return min(max(alpha, 0.0), 1.0)
    return alpha


def resolve_scoring_settings(tenant=None) -> tuple[str, float]:
    """Effective (aggregation, blend_alpha) for a tenant.

    A tenant may override the server default from Manage -> Settings; a NULL
    column means "inherit the env default". Invalid stored values fall back
    to the default rather than raising, so scoring can never be wedged by a
    bad setting. `tenant` is anything with the two attributes - the row, or
    the two columns alone as load_tenant_inputs reads them (F1).
    """
    agg, alpha = _agg(), _alpha()
    if tenant is not None:
        t_agg = getattr(tenant, "hrs_aggregation", None)
        t_alpha = getattr(tenant, "hrs_blend_alpha", None)
        if t_agg in VALID_AGGREGATIONS:
            agg = t_agg
        if t_alpha is not None:
            alpha = min(max(float(t_alpha), 0.0), 1.0)
    return agg, alpha


def score_synthetic(dataset, as_of: Optional[datetime] = None):
    """Score an in-memory synthetic dataset.

    Returns (employee_scores, campaign_scores) where:
      employee_scores : {employee_id: EmployeeScore}
      campaign_scores : list[(employee_id, CampaignScore)]
    """
    as_of = as_of or datetime.now(timezone.utc)

    # index events by (employee, campaign)
    grouped: dict[tuple[str, str], list[Event]] = defaultdict(list)
    for ev in dataset.events:
        grouped[(ev.employee_id, ev.campaign_id)].append(
            Event(event_type=ev.event_type, value=ev.value,
                  breached=ev.breached, occurred_at=ev.occurred_at)
        )

    camp_by_id = {c.campaign_id: c for c in dataset.campaigns}

    per_employee: dict[str, list[CampaignScore]] = defaultdict(list)
    ignored: dict[str, list[Ignored]] = defaultdict(list)
    campaign_scores: list[tuple[str, CampaignScore]] = []

    for (emp_id, cid), events in grouped.items():
        vector, eff_tier = dataset.assigned[(cid, emp_id)]
        ctx = CampaignContext(
            campaign_id=cid, tier=eff_tier, vector=vector,
            campaign_date=camp_by_id[cid].campaign_date,
        )
        sent_only = ignored_campaign(events, ctx)     # (d): never a campaign score (Phase 9c, D1)
        if sent_only is not None:
            ignored[emp_id].append(sent_only)
            continue
        cs = score_campaign(events, ctx)
        per_employee[emp_id].append(cs)
        campaign_scores.append((emp_id, cs))

    seniority = {e.employee_id: e.seniority_level for e in dataset.employees}
    employee_scores: dict[str, EmployeeScore] = {}
    for emp in dataset.employees:
        cs_list = per_employee.get(emp.employee_id, [])
        employee_scores[emp.employee_id] = score_employee(
            cs_list, seniority_level=seniority.get(emp.employee_id), as_of=as_of,
            aggregation=_agg(), blend_alpha=_alpha(), ignored=ignored.get(emp.employee_id, ()))

    return employee_scores, campaign_scores


@dataclass
class TenantScoringInputs:
    """Everything scoring reads for one tenant, loaded once. A trend scores
    the same data at many dates; it used to re-read and re-score the whole
    tenant for every point (audit H17).

    `groups` maps (employee_id, campaign_id) to the campaign as that person
    is scored on it and their events, oldest first (UTC); the groups keep
    the order the rows were read in."""
    aggregation: str
    blend_alpha: float
    employees: list
    groups: dict[tuple[str, str], tuple[CampaignContext, list[Event]]]
    _campaign_scores: dict = field(default_factory=dict, repr=False)
    _times: dict = field(default_factory=dict, repr=False)

    def _campaign_score(self, key: tuple[str, str],
                        until: Optional[datetime]) -> Optional[CampaignScore | Ignored]:
        """The campaign scored on the events that had happened by `until`
        (all of them when None); None if there were none yet; its Ignored
        when they were all sends - never a campaign score (the engine's
        split, engine.ignored_campaign; Phase 9c, D1)."""
        ctx, events = self.groups[key]
        if until is None:
            n = len(events)
        else:
            times = self._times.get(key)
            if times is None:
                times = self._times[key] = [e.occurred_at for e in events]
            n = bisect_right(times, until)
        if not n:
            return None
        # a campaign's score doesn't depend on the date it is looked at from
        # (only its weight in the HRS does), so each is computed once per
        # set of events - which, oldest first, is always a prefix
        cs = self._campaign_scores.get((key, n))
        if cs is None:
            sent_only = ignored_campaign(events[:n], ctx)
            cs = self._campaign_scores[(key, n)] = (sent_only if sent_only is not None
                                                    else score_campaign(events[:n], ctx))
        return cs

    def score(self, as_of: Optional[datetime] = None,
              until: Optional[datetime] = None):
        """(employee_scores, campaign_scores) as of `as_of` - see
        score_tenant_from_db. `until` keeps only the events that had
        happened by then - a trend point must not count a later campaign
        (N4); the stored scores use every event. An ignored campaign - one
        whose events by then are all sends - is no campaign score, so no row
        is stored for it: it weighs in its person's Susceptibility Index alone
        (Phase 9c, D1)."""
        as_of = as_of or datetime.now(timezone.utc)
        until = as_utc(until)

        per_employee: dict[str, list[CampaignScore]] = defaultdict(list)
        ignored: dict[str, list[Ignored]] = defaultdict(list)
        campaign_scores: list[tuple[str, CampaignScore]] = []
        for key in self.groups:
            cs = self._campaign_score(key, until)
            if cs is None:
                continue
            if isinstance(cs, Ignored):
                ignored[key[0]].append(cs)
                continue
            per_employee[key[0]].append(cs)
            campaign_scores.append((key[0], cs))

        employee_scores: dict[str, EmployeeScore] = {}
        for emp in self.employees:
            employee_scores[emp.id] = score_employee(
                per_employee.get(emp.id, []), seniority_level=_seniority(emp), as_of=as_of,
                aggregation=self.aggregation, blend_alpha=self.blend_alpha, ignored=ignored.get(emp.id, ()))

        # Apply any per-employee baseline floor written by the remediation
        # portal (e.g. a new hire held at Moderate after onboarding). The
        # floor only ever raises a score, never lowers it, and is superseded
        # once real behaviour produces a higher HRS - engine.lift_to_floor,
        # the one rule, which the explanation applies too (Phase 9c, C1).
        for emp in self.employees:
            es = employee_scores.get(emp.id)
            if es is not None:
                lift_to_floor(es, getattr(emp, "risk_floor", None))

        return employee_scores, campaign_scores

    def explain(self, employee_id: str, as_of: Optional[datetime] = None,
                until: Optional[datetime] = None) -> Optional[Explanation]:
        """One person's score as of `as_of`, step by step (engine explanation.explain; Phase 9c, C1): their
        campaigns as score() scores them - the events that had happened by `until`, in the same order, the
        ignored ones apart (D1) -, the organisation's mode and alpha, their seniority and their baseline
        floor. So its figures are the ones score() gives them at the same `as_of`: what a Recompute then
        stores. None: not one of the people loaded (one who left, or not asked for)."""
        emp = next((e for e in self.employees if e.id == employee_id), None)
        if emp is None:
            return None
        until = as_utc(until)
        parts = [cs for cs in (self._campaign_score(key, until) for key in self.groups
                               if key[0] == employee_id) if cs is not None]
        return explain([cs for cs in parts if not isinstance(cs, Ignored)], seniority_level=_seniority(emp),
                       as_of=as_of or datetime.now(timezone.utc), aggregation=self.aggregation,
                       blend_alpha=self.blend_alpha, risk_floor=getattr(emp, "risk_floor", None),
                       ignored=[cs for cs in parts if isinstance(cs, Ignored)])

    def without(self, campaign_id: str) -> TenantScoringInputs:
        """The same inputs with one campaign left out: each person's score as it would be without it (Phase
        9c, C2 - a local run's explanation: the HRS without the run, and before it). The same people, mode and
        alpha; this load's campaign scores and event times are shared - the groups kept are the same, and
        score alike."""
        return TenantScoringInputs(aggregation=self.aggregation, blend_alpha=self.blend_alpha,
                                   employees=self.employees,
                                   groups={k: v for k, v in self.groups.items() if k[1] != campaign_id},
                                   _campaign_scores=self._campaign_scores, _times=self._times)


def _seniority(emp):
    """A person's seniority as the engine takes it: the enum's value, or the text as it is."""
    sl = emp.seniority_level
    return sl.value if sl and hasattr(sl, "value") else sl


def score_tenant_from_db(session, tenant_id: str,
                         as_of: Optional[datetime] = None):
    """Score a tenant's employees from persisted InteractionEvent rows.

    Each campaign is scored on the tier and the concrete vector of
    scored_as - the campaign's own as they are now, the tier effective for
    the person (a Tier 3 for someone with no manager on file is Tier 2), a
    synthetic 'mixed' campaign on the target's drawn vector - never the
    target's stored effective_tier.
    """
    return load_tenant_inputs(session, tenant_id).score(as_of)


def load_tenant_inputs(session, tenant_id: str, employee_ids=None) -> TenantScoringInputs:
    """Read what scoring needs for one tenant (six queries, whatever the
    number of dates it is then scored at - and for the whole organisation
    a seventh that looks for kinds of events this version does not know,
    until they are said: _say_unknown_kinds, N3012).

    A local run that ended - halted or completed - before IGNORED_AFTER_DAYS
    had passed since its send is left out here for everybody who was only
    sent it (engine.cut_short; N3691): every reader goes through this load,
    so no score, summary, trend, explanation or what-if counts it or says
    that it will. A trend point before the end needs no rule of its own: the
    wait had not passed there either, so the figure is the same. A campaign
    with no sim_runs row has no end on record and counts as ever - GoPhish's,
    the seed's, and a local run after a downgrade and an upgrade, which drop
    those rows.

    `employee_ids` (a list of ids, or a SELECT of them) loads only those
    people: each person is scored on their own, and a trend shows one
    person or the caller's department (database review). Then the reads go by those people, and the
    organisation is asked of each row (db/narrowed.py; N3661); the whole organisation's go by its own
    index."""
    from app.db.models import (
        Campaign,
        CampaignTarget,
        Employee,
        InteractionEvent,
        SimRun,
        Tenant,
        known_event_kinds,
    )

    # Its two scoring settings only (None: no such organisation), never the whole row: loading it decrypts
    # its secret columns, and one this server cannot read (another ENCRYPTION_KEY) kept the organisation
    # from being scored at all - by Recompute and by the nightly step (F1; FX60's rule for the summary).
    settings_of = (session.query(Tenant.hrs_aggregation, Tenant.hrs_blend_alpha)
                   .filter(Tenant.id == tenant_id).first())
    agg, alpha = resolve_scoring_settings(settings_of)

    campaigns = {c.id: c for c in
                 session.query(Campaign).filter_by(tenant_id=tenant_id).all()}
    ended_at = func.coalesce(SimRun.halted_at, SimRun.completed_at)     # its one end; none: not in `ends`
    ends = dict(session.execute(select(SimRun.campaign_id, ended_at)
                                .where(SimRun.tenant_id == tenant_id, ended_at.is_not(None))).all())

    def only(q, tenant_column, person_column):
        if employee_ids is None:
            return q.filter(tenant_column == tenant_id)
        return q.filter(of_tenant(tenant_column, tenant_id), person_column.in_(employee_ids))

    ct = CampaignTarget
    targets = {(t.campaign_id, t.employee_id): t for t in
               only(session.query(ct), ct.tenant_id, ct.employee_id).all()}
    # Departed people (audit M6) keep their events but drop out of scoring,
    # and so out of every dashboard and the portal's feed.
    employees = only(session.query(Employee).filter_by(active=True), Employee.tenant_id, Employee.id).all()
    employees_by_id = {e.id: e for e in employees}

    grouped: dict[tuple[str, str], list[Event]] = defaultdict(list)
    # only the columns scoring reads - not whole rows with their metadata; only the kinds this version
    # knows (M3, N3010): another kind's row scores nothing - it makes no campaign scored, its person's HRS
    # and counts as without it - and is said once a day for the whole organisation (N3012)
    if employee_ids is None:
        _say_unknown_kinds(session, tenant_id)
    ev = InteractionEvent
    rows = only(session.query(ev.employee_id, ev.campaign_id, ev.event_type, ev.value,
                              ev.breached, ev.occurred_at).filter(known_event_kinds()),
                ev.tenant_id, ev.employee_id).all()
    for r in rows:
        grouped[(r.employee_id, r.campaign_id)].append(
            Event(event_type=r.event_type.value if hasattr(r.event_type, "value")
                  else r.event_type,
                  value=r.value, breached=r.breached, occurred_at=r.occurred_at)
        )

    groups: dict[tuple[str, str], tuple[CampaignContext, list[Event]]] = {}
    for (emp_id, cid), events in grouped.items():
        # oldest first; a campaign's score doesn't depend on event order
        events.sort(key=lambda e: e.occurred_at)
        camp = campaigns.get(cid)
        if camp is None or emp_id not in employees_by_id:
            continue
        tier, vector = scored_as(camp, targets.get((cid, emp_id)), employees_by_id[emp_id])
        ctx = CampaignContext(campaign_id=cid, tier=tier, vector=vector,
                              campaign_date=camp.created_at)      # a local run's: its send (sim_runs, N3660)
        if cid in ends:
            only_sent = ignored_campaign(events, ctx)
            if only_sent is not None and cut_short(only_sent, ends[cid]):
                continue
        groups[(emp_id, cid)] = (ctx, events)

    return TenantScoringInputs(aggregation=agg, blend_alpha=alpha,
                               employees=employees, groups=groups)


def scored_as(campaign, target, employee) -> tuple[int, str]:
    """(the tier, the concrete vector) a person is scored on for a campaign - the one rule: load_tenant_inputs
    scores by it, and the person API serves it beside the stored scores (Phase 9c, C3 - 9b's drawer showed the
    campaign's own tier and vector). The campaign as it is NOW: an edit in Manage (the sync links campaigns
    with a default tier and vector to refine there) or a manager added to the roster reaches the score. The
    tier is the effective one (recipients.effective_tier: a Tier 3 for someone with no manager on file is Tier
    2). A target's own vector matters only for a synthetic "mixed" campaign, where it is the person's draw;
    any other campaign is scored on its concrete vector - a real one is never "mixed" (credential harvest),
    and neither is a synthetic one's person with events but no target row."""
    if target is not None and is_mixed(campaign.attack_vector) and not campaign.external_ref:
        drawn = target.assigned_vector
        vector = drawn.value if hasattr(drawn, "value") else drawn
    else:
        vector = concrete_vector(campaign.attack_vector).value
    return effective_tier(campaign.tier, employee), vector


def unknown_event_kinds(session, tenant_id: str) -> dict[str, int]:
    """The organisation's events of kinds this version does not know (M3): {the kind as stored: how many}. The
    kind is read as text - loaded as an EventType, such a value fails."""
    from app.db.models import InteractionEvent, known_event_kinds
    kind = type_coerce(InteractionEvent.event_type, String())
    return dict(session.execute(select(kind, func.count())
                                .where(InteractionEvent.tenant_id == tenant_id, ~known_event_kinds())
                                .group_by(kind)).all())


def _say_unknown_kinds(session, tenant_id: str) -> None:
    """A WARNING that the organisation's events hold kinds this version does not know - every read leaves
    them out (N3010) - naming the organisation, how many and each kind with its count; never a person's
    address or a secret: the kind and a count are all it reads (N3012). At most once an UNKNOWN_SAID_EVERY
    per organisation in this process; until it is said, looked for at each scoring read of the whole
    organisation (Recompute's, the nightly step's, the portal's floor write's): one aggregate query beside
    the read it comes with."""
    now = datetime.now(timezone.utc)
    with _unknown_lock:
        said = _unknown_said.get(tenant_id)
        if said is not None and now - said < UNKNOWN_SAID_EVERY:
            return
    found = unknown_event_kinds(session, tenant_id)
    if not found:
        return
    with _unknown_lock:
        said = _unknown_said.get(tenant_id)
        if said is not None and now - said < UNKNOWN_SAID_EVERY:      # said meanwhile, by another request
            return
        _unknown_said[tenant_id] = now
    kinds = ", ".join(f"{one_line(kind)!r}: {n}"
                      for kind, n in sorted(found.items(), key=lambda kind_n: str(kind_n[0])))
    log.warning("scoring: organisation %s holds %d event(s) of kinds this version does not know (%s) - "
                "left out of its scores and of every count and list, as if they were not there (a newer "
                "version's, read after going back to this one?); said at most once a day",
                tenant_id, sum(found.values()), kinds)
