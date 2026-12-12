import React, { useEffect, useRef, useState } from "react";
import Skeleton from "./Skeleton.jsx";
import { getSummary, getDepartments, getOrgTrend, sharedCampaigns } from "../api.js";
import { focusIsStill } from "../hooks.js";
import { localDateTime } from "../time.js";
import { BandChip, BAND_COLOR, TrendSparkline, people } from "./shared.jsx";
import { Icon } from "./icons.jsx";

// The Overview says the date of each part (Phase 8, N1008 - the user's answer 6). The tiles, the bands and the
// heatmap are drawn from the saved scores: each says when they were computed (the summary's `scores_as_of`, N1007),
// as the console shows its other times - nothing when the server sends no time (none counted, or an older server).
// The trend is worked out from the events whenever it is read (its newest point is now): "as of today".
function ScoresAsOf({ at }) {
  if (!at) return null;
  return <p className="as-of">Scores as of <time dateTime={at}>{localDateTime(at)}</time></p>;
}
const DAY_MS = 24 * 3600_000;
const STALE_MS = 3 * DAY_MS;          // saved scores older than this bring the note
function StaleNote({ at, canRecompute }) {
  const age = at ? Date.now() - Date.parse(at) : 0;
  if (!(age > STALE_MS)) return null;
  return (
    <p className="banner banner-info overview-note">
      These scores are {Math.floor(age / DAY_MS)} days old.{" "}
      {canRecompute ? "Recompute to count the latest events." : "Ask an administrator to recompute them."}
    </p>
  );
}

function Stat({ label, value, sub }) {
  return (
    <div className="panel stat fade-in">
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {sub && <div className="sub">{sub}</div>}
    </div>
  );
}

function Distribution({ dist, total }) {
  return (
    <div className="dist">
      {["Low", "Moderate", "High", "Critical"].map((b) => {
        const n = dist?.[b] || 0;
        const pct = total ? (n / total) * 100 : 0;
        return (
          <div className="dist-row" key={b}>
            <BandChip band={b} />
            <div className="dist-track">
              <div className="dist-fill" style={{ width: `${pct}%`, background: BAND_COLOR[b] }} />
            </div>
            <div className="mono dim" style={{ textAlign: "right" }}>{n}</div>
          </div>
        );
      })}
    </div>
  );
}

function Heatmap({ depts }) {
  if (!depts?.length) return <div className="faint">No department data.</div>;
  return (
    <div className="heat">
      {/* the band in words with a dot - never colour alone; the cell's edge and tint follow it (S12) */}
      {depts.map((d) => (
        <div className="heat-cell" key={d.department} data-band={d.band}>
          <div className="heat-top">
            <div className="dept">{d.department}</div>
            <BandChip band={d.band} />
          </div>
          <div className="meta">{d.employees} {d.employees === 1 ? "person" : "people"}</div>
          <div className="heat-foot">
            <div className="score">{d.mean_hrs}</div>
            <div className={`worst${d.worst_hrs >= 50 ? " hot" : ""}`}>Worst: {d.worst_hrs}</div>
          </div>
        </div>
      ))}
    </div>
  );
}

// each step a count and a share of the people targeted - nobody targeted: 0 % (S12)
function CampaignRow({ c }) {
  const pct = (n) => (c.targets ? Math.round((n / c.targets) * 100) : 0);
  return (
    <div className="camp">
      <span className="tier">T{c.tier}</span>
      <div className="cname">
        <div className="t">{c.name}</div>
        <div className="v">{c.vector.replace(/_/g, " ")} - {c.targets} targeted - avg depth {c.mean_depth}</div>
      </div>
      <div className="funnel">
        <span className="seg seg-open">Open: {c.opened} ({pct(c.opened)}%)</span>
        <span className="arrow" aria-hidden="true">{"\u203a"}</span>
        <span className="seg seg-click">Click: {c.clicked} ({pct(c.clicked)}%)</span>
        <span className="arrow" aria-hidden="true">{"\u203a"}</span>
        <span className={`seg ${c.submitted > 0 ? "seg-submit" : "seg-zero"}`}>
          {c.submitted > 0 && <Icon name="alert" />}Submit: {c.submitted} ({pct(c.submitted)}%)
        </span>
        {c.reported > 0 && (
          <span className="seg seg-report"><Icon name="check" />Reported: {c.reported} ({pct(c.reported)}%)</span>
        )}
      </div>
    </div>
  );
}

// `canRecompute`: the person may recompute (the note says what they can do about old scores)
// `focusCampaigns`: a department viewer's Campaign alerts entry asked for the campaigns panel (F9): its heading takes
// the focus once it is drawn - unless the person has moved the focus while the page was read (RL2) - and
// `onCampaignsShown` tells App the ask is used up, either way: one entry, one move (C-1 = A-2 = R-2)
export default function Overview({ tenantId, refreshKey, canRecompute = false, focusCampaigns = false,
                                   onCampaignsShown = () => {} }) {
  const campaignsTitle = useRef(null);
  useEffect(() => {
    if (!focusCampaigns || !campaignsTitle.current) return;
    if (focusIsStill(null)) campaignsTitle.current.focus();
    onCampaignsShown();
  });
  const [summary, setSummary] = useState(null);
  const [depts, setDepts] = useState(null);
  const [camps, setCamps] = useState(null);
  const [trend, setTrend] = useState(null);
  const [trendErr, setTrendErr] = useState("");    // the trend's own read failed: its panel says so (12.3)
  const [err, setErr] = useState("");

  useEffect(() => {
    let live = true;
    setErr("");
    setSummary(null);
    setTrend(null);
    setTrendErr("");
    // the campaigns read afresh - and left for Campaign alerts (F9)
    Promise.all([getSummary(tenantId), getDepartments(tenantId), sharedCampaigns(tenantId, refreshKey, { fresh: true })])
      .then(([s, d, c]) => {
        if (!live) return;
        setSummary(s);
        setDepts(d);
        setCamps(c);
      })
      .catch((e) => live && setErr(e.message));      // a read left behind says nothing (FR1, RR5 - as N751)
    getOrgTrend(tenantId, 8)
      .then((t) => live && setTrend(t.points))
      .catch((e) => live && setTrendErr(e.message));
    return () => { live = false; };
  }, [tenantId, refreshKey]);

  // said: the skeleton's "Loading overview..." went with its region (A-7)
  if (err) return <div className="center-msg" role="alert">Couldn't load overview: {err}</div>;
  // drawn as its tiles and panels while read - and said, in a status region his had not (F6, B14)
  if (!summary) return <Skeleton words="Loading overview..." shape="overview" />;

  const total = summary.scored || 0;
  // a department viewer's trend is the department's - its panel says so (S13b; it said "Org")
  const trendTitle = summary.scope?.department ? `${summary.scope.department} HRS trend` : "Org HRS trend";
  return (
    <div className="grid" style={{ gap: 16 }}>
      <StaleNote at={summary.scores_as_of} canRecompute={canRecompute} />
      <div className="tiles">
        <div className="grid cols-4">
          <Stat label="Mean HRS" value={summary.mean_hrs} sub={`peak ${summary.max_hrs}`} />
          <Stat label="Employees scored" value={total}
                sub={`${summary.campaigns} campaign${summary.campaigns === 1 ? "" : "s"}`} />
          <Stat label="Mean susceptibility" value={summary.mean_susceptibility} sub="how easily fooled" />
          {/* a count of people, each once - the viewer's own (the server's `summary`, N1126) - never of submissions
              (N1136) */}
          <Stat label="People with a breached password" value={summary.employees_with_breached_submission}
                sub="submitted in a campaign" />
        </div>
        <ScoresAsOf at={summary.scores_as_of} />
      </div>

      <div className="grid cols-2">
        {/* the bands and, under them, the trend - one column (S12) */}
        <div className="stack">
          <div className="panel fade-in">
            <div className="panel-head">
              <h2>Risk band distribution</h2>
              <span className="eyebrow">{summary.scope?.department ? summary.scope.department : "whole org"}</span>
            </div>
            <div className="panel-body">
              <Distribution dist={summary.band_distribution} total={total} />
              <ScoresAsOf at={summary.scores_as_of} />
            </div>
          </div>

          {trendErr && (
            <div className="panel fade-in">
              <div className="panel-head"><h2>{trendTitle}</h2></div>
              <div className="panel-body"><div className="faint">Couldn't load trend: {trendErr}</div></div>
            </div>
          )}
          {!trendErr && trend && trend.length >= 2 && (
            <div className="panel fade-in">
              <div className="panel-head">
                <h2>{trendTitle}</h2>
                <span className="eyebrow">mean - last {trend.length} weeks</span>
              </div>
              <div className="panel-body">
                <TrendSparkline
                  points={trend.map((p) => ({ hrs: p.mean_hrs }))}
                  field="hrs"
                  height={90}
                  label="Mean Human Risk Score"
                />
                {/* in Trends' words (RA9) */}
                <div className="trend-foot faint">
                  {people(trend[trend.length - 1].high_or_critical)} at High or Critical
                </div>
                <p className="as-of">Trend as of today</p>
              </div>
            </div>
          )}
        </div>

        <div className="panel fade-in">
          <div className="panel-head">
            <h2>Department heatmap</h2>
            <span className="eyebrow">mean HRS</span>
          </div>
          <div className="panel-body">
            <Heatmap depts={depts} />
            <ScoresAsOf at={summary.scores_as_of} />
          </div>
        </div>
      </div>

      <div className="panel fade-in">
        <div className="panel-head">
          {/* a department viewer's Campaign alerts entry brings the focus here (F9) */}
          <h2 ref={campaignsTitle} tabIndex={-1}>Campaigns</h2>
          <span className="eyebrow">most recent first</span>
        </div>
        <div className="panel-body" style={{ paddingTop: 4, paddingBottom: 4 }}>
          {/* a department viewer is served only the campaigns that reached their people (N1139): none is not "no
              campaigns" - the organisation may have run many */}
          {camps?.length ? camps.map((c) => <CampaignRow key={c.campaign_id} c={c} />)
            : <div className="faint">{summary.scope?.department ? "No campaign has reached your department yet."
              : "No campaigns."}</div>}
        </div>
      </div>
    </div>
  );
}
