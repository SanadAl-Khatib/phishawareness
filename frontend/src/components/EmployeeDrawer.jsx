import React, { useEffect, useId, useState } from "react";
import { getEmployee, getEmployeeTrend } from "../api.js";
import { getExplanation } from "../explainApi.js";
import Dialog from "./Dialog.jsx";
import { Icon } from "./icons.jsx";
import ScoreExplanation from "./ScoreExplanation.jsx";
import { BandChip, Meter, DepthLadder, TrendSparkline, reportedWithoutEngaging } from "./shared.jsx";

// A person's drill-down (Phase 8, P1): a real dialog at the side (Dialog `side`) - named by its heading, the
// person's name, known from the row before the answer comes; the focus on its Close button; the page behind it
// inert and Tab kept inside; Escape, Close or a click beside it closes it and the focus goes back to the row's
// button. A read that fails says so where its part would be (12.3) - the person's, or the trend's.
// Phase 9c (C4): under the campaigns, how the score adds up live now (ScoreExplanation), from a read of its own
// (explainApi.getExplanation) - the parts above draw whatever it answers: while it is read, one line says so; a
// failure is one line, with no heading or link (N3258) - and the link to "How this score is calculated" for the
// person calls `onCalculation(personId)` (App's: the drawer is a dialog, so the console makes the move - TR-08).
export default function EmployeeDrawer({ tenantId, employeeId, name, onClose, onCalculation }) {
  const nameId = useId();
  const [emp, setEmp] = useState(null);
  const [err, setErr] = useState("");
  const [trend, setTrend] = useState(null);
  const [trendErr, setTrendErr] = useState("");
  const [explained, setExplained] = useState(null);
  const [explainErr, setExplainErr] = useState("");

  useEffect(() => {
    let live = true;
    setEmp(null);
    setTrend(null);
    setErr("");           // a previous person's error must not stick (audit H18)
    setTrendErr("");
    setExplained(null);
    setExplainErr("");
    getEmployee(tenantId, employeeId)
      .then((e) => live && setEmp(e))
      .catch((e) => live && setErr(e.message));
    getEmployeeTrend(tenantId, employeeId, 8)
      .then((t) => live && setTrend(t.points))
      .catch((e) => live && setTrendErr(e.message));
    getExplanation(tenantId, employeeId)
      .then((x) => live && setExplained(x))
      .catch((e) => live && setExplainErr(e.message));
    return () => { live = false; };
  }, [tenantId, employeeId]);

  return (
    <Dialog side labelledBy={nameId} onCancel={onClose}>
      <div className="drawer-head">
        <div className="top">
          <div>
            <h2 id={nameId}>{emp ? emp.full_name : name}</h2>
            {emp && <div className="sub">{emp.job_title} - {emp.department}</div>}
          </div>
          <button type="button" className="x-btn" onClick={onClose} aria-label="Close"><Icon name="close" /></button>
        </div>

        {emp && (
          <>
            <div className="score-head">
              <div>
                <div className="big" style={{ color: "var(--text)" }}>{emp.hrs}</div>
              </div>
              <div style={{ paddingBottom: 6 }}>
                {/* "/ 100" is read "slash 100": heard "out of 100", as on Trends (RA9) */}
                <span className="of"><span aria-hidden="true">/ 100</span><span className="sr-only">out of 100</span> HRS</span>{" "}
                <BandChip band={emp.hrs_band} />
              </div>
            </div>
            <div style={{ marginTop: 10 }}><Meter value={emp.hrs} /></div>

            <div className="metric-row">
              <div className="m">
                <div className="k">Susceptibility</div>
                <div className="v">{emp.susceptibility_index}</div>
              </div>
              <div className="m">
                <div className="k">Org-risk</div>
                <div className="v">{emp.org_risk}</div>
              </div>
              <div className="m">
                <div className="k">Campaigns</div>
                <div className="v">{emp.campaigns.length}</div>
              </div>
            </div>
          </>
        )}
      </div>

      {/* while the person is read: one status region, the same one from "Loading..." to a failure - the focus is
          on Close, so a line found only by reading was never heard (RA12) */}
      {!emp && (
        <div className="drawer-body center-msg" role="status">
          {err ? `Couldn't load: ${err}` : <><span className="spinner" />Loading...</>}
        </div>
      )}
      {emp && (
        <div className="drawer-body">
          {emp.summary && <div className="summary-line">{emp.summary}</div>}

          {/* the section titles are headings under the person's name, as Trends' are (RA12) */}
          {trendErr && (
            <div className="trend-block">
              <h3 className="section-label">HRS trend</h3>
              <div className="faint">Couldn't load trend: {trendErr}</div>
            </div>
          )}
          {!trendErr && trend && trend.length >= 2 && (
            <div className="trend-block">
              <h3 className="section-label">HRS trend - last {trend.length} weeks</h3>
              <TrendSparkline points={trend} field="hrs" label="Human Risk Score" />
            </div>
          )}

          <h3 className="section-label">Compromise depth by campaign</h3>
          {emp.campaigns.map((c) => (
            <div className="camp-item" key={c.campaign_id}>
              <div className="row1">
                {/* "T2" / "T-" for the eye; "T dash" was what a screen reader heard (RA9) */}
                <span className="tier">
                  <span aria-hidden="true">T{c.tier ?? "-"}</span>
                  <span className="sr-only">{c.tier == null ? "Tier not known" : `Tier ${c.tier}`}</span>
                </span>
                <span className="t">{c.campaign_name || c.vector.replace(/_/g, " ")}</span>
                {c.reported && <span className="tag reported">reported</span>}
                {c.breached && <span className="tag breached">breached password</span>}
                <span className="risk-num">risk {c.campaign_risk_severity}</span>
              </div>
              <DepthLadder
                vector={c.vector}
                reasons={c.reasons}
                depth={c.compromise_depth}
              />
              <div className="ladder-caption">
                <span className="faint">{c.vector.replace(/_/g, " ")}</span>
                {/* no "reached 0%" where no step was counted (F-c, R11-1) */}
                <span className="mono dim">
                  depth {c.compromise_depth}
                  {!reportedWithoutEngaging(c.reasons) && ` - reached ${Math.round((c.penetration_ratio || 0) * 100)}%`}
                </span>
              </div>
            </div>
          ))}
          {!emp.campaigns.length && <div className="faint">No campaign activity recorded.</div>}

          <div style={{ marginTop: 16 }}>
            {explainErr ? <div className="faint">Couldn't load how this score adds up: {explainErr}</div>
              : !explained ? <div className="faint">Working out how this score adds up...</div>
              : <ScoreExplanation explanation={explained}
                                  onCalculation={onCalculation && (() => onCalculation(employeeId))} />}
          </div>
        </div>
      )}
    </Dialog>
  );
}
