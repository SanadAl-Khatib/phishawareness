import React, { useEffect, useId, useState } from "react";
import { OUTSIDE_COUNTRY, getOrgTrend } from "../api.js";
import { useSettings } from "../hooks.js";
import { shortDay } from "../time.js";
import { BandChip, bandOf, people } from "./shared.jsx";
import Skeleton from "./Skeleton.jsx";

// Org-level HRS trend. The backend re-scores the tenant at several past dates (decay makes older failures weigh
// less at each point), so this shows how the mean moved without any historical-snapshot table.
// Phase 8, S13: where the mean stands now and how it moved, in numbers and in words; one chart - the mean as a line
// on its own scale (left axis), the people at High or Critical as bars (right axis), in flat fills (G21) - told in
// one sentence, every value being in the period table under it (so no pointer tooltip: N749); the range as pressed
// buttons, drawn while a range is read too (N752).

const RANGES = [8, 12, 26];
const LATEST = 8;                                          // the period table's rows until "Show all"
const WORDS = { worse: "Higher risk", better: "Lower risk", steady: "Holding steady" };

const signed = (v) => `${v > 0 ? "+" : "−"}${Math.abs(v).toFixed(1)}`;      // a real minus sign

// The line's own scale: the readings with room around them, in round steps (1, 2, 5, 10 ...), within 0-100 - an
// organisation in the teens shows its movement instead of lying flat on the floor of 0-100. The left axis names it.
function scaleOf(values) {
  const low = Math.min(...values);
  const high = Math.max(...values);
  const room = Math.max(1.2, (high - low) * 0.4);
  const from = Math.max(0, low - room);
  const to = Math.min(100, high + room);
  const rough = (to - from) / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].find((k) => rough <= k * power) * power;
  const bottom = Math.floor(from / step) * step;
  const top = Math.ceil(to / step) * step;
  const ticks = [];
  for (let k = 0; bottom + k * step <= top + step / 1000; k += 1) ticks.push(Math.round((bottom + k * step) * 100) / 100);
  return { bottom, top, ticks };
}

// `scope`: a department viewer's department - the trend is that department's, and the page says so (S13b)
export default function Trends({ tenantId, refreshKey, scope = null, settings: given, onSettings }) {
  // the range: App's - Trends' address keeps it (R1d), eight weeks, the first look, left out - or its own, drawn alone
  const [settings, setSettings] = useSettings(given, onSettings);
  const weeks = RANGES.find((w) => String(w) === settings.weeks) ?? RANGES[0];
  const [points, setPoints] = useState(null);
  // a failed read: {message, outside} - outside: refused as a network outside the trusted countries, which the
  // shell's alert says (X6, N1019: said once - here only that the trend could not load)
  const [err, setErr] = useState(null);
  // "Show all" is for the range it was pressed on: another range - pressed, or the address's - starts again from its
  // latest periods, and so does that range when it comes back (R-5: the range was kept, and coming back to it showed
  // the whole table again). Forgotten as the range changes - in the render that shows the new one, from wherever the
  // change came; a refresh of the same range keeps it.
  const [allOf, setAllOf] = useState(null);
  const [rangeShown, setRangeShown] = useState(weeks);
  if (rangeShown !== weeks) {
    setRangeShown(weeks);
    setAllOf(null);
  }
  const showAll = allOf === weeks;

  useEffect(() => {
    let live = true;
    setErr(null);
    setPoints(null);
    getOrgTrend(tenantId, weeks)
      .then((r) => live && setPoints(r.points))
      // a range left behind says nothing over the one chosen (N751)
      .catch((e) => live && setErr({ message: e.message, outside: e.code === OUTSIDE_COUNTRY }));
    return () => { live = false; };
  }, [tenantId, weeks, refreshKey]);

  const choose = (w) => setSettings(w === RANGES[0] ? {} : { weeks: String(w) });
  const latest = points && points[points.length - 1];

  return (
    <div className="panel trend-board fade-in">
      <div className="panel-head trend-head">
        <div>
          <h2>Risk trend - {scope || "organisation"}</h2>
          <p className="trend-sub">Mean Human Risk Score over time. Lower is better.</p>
        </div>
        <div className="trend-range" role="group" aria-label="Trend range">
          {RANGES.map((w) => (
            <button key={w} type="button" aria-pressed={weeks === w} onClick={() => choose(w)}>{w} weeks</button>
          ))}
        </div>
      </div>
      <div className="panel-body trend-body">
        {/* what the body says - reading, a failure, not enough - in a status region on the page from the start, so
            a range press is answered in words (FR1, RA6); the drawing is outside it */}
        <div role="status">
          {err ? <div className="center-msg">{err.outside ? "Couldn't load trend." : `Couldn't load trend: ${err.message}`}</div>
            // drawn as its chart while read, said by this region - no second one inside it (F6)
            : !points ? <Skeleton words="Computing trend..." shape="chart" live={false} />
            : points.length < 2 ? <div className="center-msg">Not enough history to plot a trend yet.</div>
            // nobody scored: the backend's mean of 0 is no reading (N750)
            : !latest.n ? <div className="center-msg">No one is scored here yet.</div>
            // drawn: the range now on screen, in its button's words - "Computing trend..." is never the last thing
            // said (X6, N1019); seen on the pressed button
            : <span className="sr-only">Showing {weeks} weeks.</span>}
        </div>
        {!err && points && points.length >= 2 && latest.n
          ? <Drawn points={points} scope={scope} showAll={showAll} onShowAll={() => setAllOf((of) => (of === weeks ? null : weeks))} />
          : null}
      </div>
    </div>
  );
}

function Drawn({ points, scope, showAll, onShowAll }) {
  const headId = useId();
  const n = points.length;
  const means = points.map((p) => Math.min(100, Math.max(0, p.mean_hrs)));
  const counts = points.map((p) => Math.max(0, p.high_or_critical));
  const now = means[n - 1];
  const atRisk = counts[n - 1];
  const change = Math.round((now - means[0]) * 10) / 10;
  const direction = change > 0 ? "worse" : change < 0 ? "better" : "steady";
  const since = shortDay(points[0].date);
  const told = `${scope || "Organisation"} mean HRS ${now.toFixed(1)} out of 100, `
    + `${change ? `${change > 0 ? "up" : "down"} ${Math.abs(change).toFixed(1)} points` : "unchanged"} since ${since}, `
    + `with ${people(atRisk)} at High or Critical. Every period's values are in the table below.`;

  const scale = scaleOf(means);
  const most = Math.max(1, ...counts);
  const x = (i) => ((i + 0.5) / n) * 100;            // each period in the middle of its own column - its bar too
  const y = (v) => 100 - ((v - scale.bottom) / (scale.top - scale.bottom)) * 100;
  const line = means.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(2)},${y(v).toFixed(2)}`).join(" ");
  const area = `${line} L${x(n - 1).toFixed(2)},100 L${x(0).toFixed(2)},100 Z`;
  // the dates under the chart, counted back from the latest: all of up to eight, else about six; a phone hides
  // every other one of those (.thin)
  const every = n <= 8 ? 1 : Math.ceil(n / 6);
  const rows = points.map((p, i) => ({ p, i })).slice(showAll ? 0 : -LATEST);

  return (
    <>
      <div className="trend-summary">
        <div className="trend-now">
          <div className="trend-kicker">Mean HRS now</div>
          <div className="trend-score-row">
            <strong>{now.toFixed(1)}</strong>
            <span className="trend-score-of" aria-hidden="true">/100</span>
            <span className="sr-only"> out of 100</span>
            <BandChip band={bandOf(now)} />
          </div>
          <div className="trend-context">{people(points[n - 1].n)} scored - {atRisk} at High or Critical</div>
        </div>
        <div className="trend-change">
          <div className="trend-kicker">Since {since}</div>
          <div className={`trend-change-value ${direction}`}>{change ? `${signed(change)} points` : "No change"}</div>
          <div className="trend-context">{WORDS[direction]}</div>
        </div>
      </div>

      <div className="tr-chart">
        <div className="tr-legend">
          <span className="tr-key line"><i aria-hidden="true" />Mean HRS</span>
          <span className="tr-key bars"><i aria-hidden="true" />People at High or Critical</span>
        </div>
        <div className="tr-frame">
          <div className="tr-axis tr-axis-left" aria-hidden="true">
            {scale.ticks.map((t) => <span key={t} style={{ bottom: `${100 - y(t)}%` }}>{t}</span>)}
          </div>
          <div className="tr-plot" role="img" aria-label={told}>
            <svg className="tr-svg" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true" focusable="false">
              <path className="tr-area" d={area} />
              {scale.ticks.map((t) => <line key={t} className="tr-grid" x1="0" x2="100" y1={y(t)} y2={y(t)} />)}
            </svg>
            <div className="tr-bars" aria-hidden="true">
              {counts.map((c, i) => (
                <span className="tr-col" key={i}>
                  <span className={`tr-bar${i === n - 1 ? " is-current" : ""}${c ? "" : " is-zero"}`}
                        style={c ? { height: `${(c / most) * 100}%` } : undefined} />
                </span>
              ))}
            </div>
            <svg className="tr-svg" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true" focusable="false">
              <path className="tr-line" d={line} />
            </svg>
            <div className="tr-dots" aria-hidden="true">
              {means.map((v, i) => (
                <span key={i} className={`tr-dot${i === n - 1 ? " is-current" : ""}`}
                      style={{ left: `${x(i)}%`, top: `${y(v)}%` }} />
              ))}
            </div>
          </div>
          <div className="tr-axis tr-axis-right" aria-hidden="true">
            {[...new Set([most, Math.round(most / 2), 0])].map((c) => (
              <span key={c} style={{ bottom: `${(c / most) * 100}%` }}>{c}</span>
            ))}
          </div>
        </div>
        <div className="tr-xaxis" aria-hidden="true">
          {points.map((p, i) => (n - 1 - i) % every === 0 && (
            <span key={i} className={`tr-xlabel${(n - 1 - i) % (2 * every) ? " thin" : ""}`}
                  style={{ left: `${x(i)}%` }}>{shortDay(p.date)}</span>
          ))}
        </div>
        <p className="tr-note">
          Bars count the people at <strong>High or Critical</strong> (right axis). The line is the decay-weighted
          mean HRS (left axis). A falling line means less risk, but the mean also falls with time alone, because
          older mistakes count less.
        </p>
      </div>

      <div className="trend-detail-head">
        <div>
          <h3 className="section-label" id={headId}>Period detail</h3>
          <p className="trend-detail-sub">
            {rows.length === n ? `All ${n} weeks, oldest first` : `The latest ${rows.length} of ${n} weeks, oldest first`}
          </p>
        </div>
        {n > LATEST && (
          <button type="button" className="link-btn" onClick={onShowAll}>
            {showAll ? `Show the latest ${LATEST} only` : `Show all ${n} weeks`}
          </button>
        )}
      </div>
      {/* a keyboard scrolls it on a phone: a named region that takes the focus (axe scrollable-region-focusable) */}
      <div className="trend-table-wrap" role="region" aria-labelledby={headId} tabIndex={0}>
        <table className="trend-table">
          <caption className="sr-only">The mean HRS, its band and the people at High or Critical, period by period</caption>
          <thead>
            <tr>
              <th scope="col">Period</th>
              <th scope="col" className="num">Mean HRS</th>
              <th scope="col">Band</th>
              <th scope="col" className="num">High or Critical</th>
              <th scope="col" className="num">Change</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ p, i }) => {
              const step = i ? Math.round((means[i] - means[i - 1]) * 10) / 10 : null;
              return (
                <tr key={i} className={i === n - 1 ? "is-current" : undefined}>
                  <th scope="row">
                    {/* written as the summary and the axis write it, the day itself for whatever reads the page (RA9) */}
                    <time dateTime={p.date}>{shortDay(p.date)}</time>
                    {i === n - 1 && <>{" "}<span className="trend-current-tag">latest</span></>}
                  </th>
                  <td className="num">{means[i].toFixed(1)}</td>
                  <td><BandChip band={bandOf(means[i])} /></td>
                  <td className="num">{counts[i]}</td>
                  <td className={`num delta ${step > 0 ? "up" : step < 0 ? "down" : "flat"}`}>
                    {step === null
                      ? <><span aria-hidden="true">{"—"}</span><span className="sr-only">No earlier period</span></>
                      : step === 0 ? "0.0"
                      : <><span aria-hidden="true">{step > 0 ? "▲ " : "▼ "}</span>{signed(step)}</>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}
