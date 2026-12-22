import React, { useCallback, useEffect, useState } from "react";
import { getEmployee } from "../api.js";
import { WHAT_IF_DAYS, getExplanation } from "../explainApi.js";
import { asWeight, blendOf, figure } from "../figures.js";
import { useLatest } from "../hooks.js";
import { localDate } from "../time.js";
import ScrollBox from "./ScrollBox.jsx";
import { BandChip, Meter } from "./shared.jsx";

// The what-if (Phase 9c, C7; decision 32 (3)): one person's score today and some days ahead with no new event, on the
// page "How this score is calculated". Each column is the server's own explanation as of that day
// (explainApi.getExplanation): nothing is projected here, and nothing is stored. Under it, what makes the score fall by
// time alone and what does not - engine.weigh()'s rules, held to it by the test. `personId`: from a drawer's link (the
// address has the id, never a name), so their name is the person API's.
const MODE = { average: () => "the average", peak: () => "the peak", blend: (x) => `the blend, alpha ${figure(x.alpha, 5)}` };
// the peak and the average as written: that day's HRS, to one decimal, comes from them by the organisation's mode (the
// peak alone is a blend of alpha 1, the average of alpha 0) - but where the portal's floor holds it
const ALPHA = { average: () => 0, peak: () => 1, blend: (x) => x.alpha };
const isHeld = (x) => x.risk_floor !== null && x.risk_floor !== undefined;
const madeOf = (x) => (isHeld(x) ? [figure(x.peak), figure(x.average)]
  : blendOf(ALPHA[x.mode](x), x.peak, x.average, x.hrs, 1));
const dayOf = (x) => localDate(new Date(Date.parse(x.live_at) + x.as_of_days * 86_400_000).toISOString());
const counted = (x) => x.ignored.filter((c) => c.counts).length;
const P = ({ children }) => <p className="int-intro">{children}</p>;

function Row({ name, columns, value }) {
  return (
    <tr>
      <th scope="row">{name}</th>
      {columns.map((x) => <td key={x.as_of_days} className="mono">{value(x)}</td>)}
    </tr>
  );
}

function Ahead({ columns, c }) {
  const [today] = columns;
  const held = columns.find(isHeld);
  const floor = figure(c.EVIDENCE_FLOOR);
  return (
    <>
      {!today.campaigns.length && <P>No campaign is scored for this person yet, so there is nothing for time to lower.</P>}
      <P>Worked out now, from the events there are today, as if nothing more happens: no click, no report, no new campaign.
        Nothing of it is stored.</P>
      <ScrollBox label="The score ahead">
        <table className="table what-if">
          <thead>
            <tr>
              <th scope="col" />
              {columns.map((x) => (
                <th scope="col" key={x.as_of_days}>
                  {x.as_of_days ? `In ${x.as_of_days} days` : "Today"} <span className="faint">{dayOf(x)}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">HRS</th>
              {columns.map((x) => (
                <td key={x.as_of_days}>
                  <span className="calc-line"><span className="calc-figure mono">{x.hrs.toFixed(1)}</span>{" "}
                    <BandChip band={x.band} /></span>
                  <Meter value={x.hrs} />
                </td>
              ))}
            </tr>
            <Row name="The peak" columns={columns} value={(x) => madeOf(x)[0]} />
            <Row name="The average" columns={columns} value={(x) => madeOf(x)[1]} />
            <Row name="The weights' sum" columns={columns} value={(x) => asWeight(x.sum_w)} />
            <Row name="The Susceptibility Index" columns={columns} value={(x) => figure(x.si, 1)} />
            {columns.some((x) => counted(x)) && (
              <Row name="Campaigns only sent, a 0 each in it" columns={columns} value={counted} />
            )}
          </tbody>
        </table>
      </ScrollBox>
      <P><strong>What makes it fall</strong> is time alone: each campaign's weight halves every{" "}
        {figure(c.DECAY_HALF_LIFE_DAYS)} days, so the peak - the worst campaign as it stands that day - falls from the first
        day.</P>
      <P><strong>What time alone does not lower</strong> is the average, while the campaigns' weights add up to {floor} or
        more: they all age alike, so their average stays. It falls once the weights add up to less than {floor}. This
        organisation's HRS is {MODE[today.mode](today)}.</P>
      <P>The Susceptibility Index is such an average too. A campaign the person was only sent counts in it as a 0 from{" "}
        {today.ignored_after_days} days after its send, which can lower the index; it never touches the HRS.</P>
      {held && (
        <P>The remediation portal's baseline floor holds this person's HRS at {figure(held.risk_floor, 1)} or more, however
          long nothing happens.</P>
      )}
    </>
  );
}

export function WhatIf({ tenantId, personId, constants }) {
  const latest = useLatest();
  const [found, setFound] = useState(null);                // {name, columns}
  const [err, setErr] = useState("");
  const read = useCallback(() => {
    const current = latest();
    setErr("");
    Promise.all([getEmployee(tenantId, personId), ...WHAT_IF_DAYS.map((days) => getExplanation(tenantId, personId, days))])
      .then(([person, ...columns]) => current() && setFound({ name: person.full_name, columns }))
      .catch((e) => current() && setErr(e.message));
  }, [tenantId, personId, latest]);
  useEffect(() => { read(); }, [read]);

  return (
    <div className="panel">
      <div className="panel-head">
        <h2>{found ? `${found.name}'s score if nothing more happens` : "One person's score ahead"}</h2>
      </div>
      <div className="panel-body">
        {err ? (
          <>
            <p className="faint">Couldn't work out this person's score ahead: {err}</p>
            <button type="button" className="btn btn-xs" onClick={read}>Try again</button>
          </>
        ) : !found ? <p className="faint">Working out this person's score ahead...</p>
          : <Ahead columns={found.columns} c={constants} />}
      </div>
    </div>
  );
}

// ... and, on the page opened for nobody, how to see a person's
export function WhatIfHow() {
  return (
    <div className="panel">
      <div className="panel-head"><h2>One person's score ahead</h2></div>
      <div className="panel-body">
        <P>To see a person's score in {WHAT_IF_DAYS.slice(1, -1).join(", ")} and {WHAT_IF_DAYS.at(-1)} days if nothing more
          happens, open them on People and press "How this score is calculated" in their drawer.</P>
      </div>
    </div>
  );
}
