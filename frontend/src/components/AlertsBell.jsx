import React, { useEffect, useId, useRef, useState } from "react";
import { sharedCampaigns } from "../api.js";
import Announce from "./Announce.jsx";
import { Icon } from "./icons.jsx";

const MOST = 6;
// what this browser has seen of an organisation's campaigns: each campaign's id and its submissions then - no name,
// no email; per browser, not per account (the user's known limit)
const KEY = (tid) => `phish_campaign_alerts_${tid}`;
function seenOf(tid) {
  try {
    const seen = JSON.parse(localStorage.getItem(KEY(tid)));
    return seen && typeof seen === "object" && !Array.isArray(seen) ? seen : {};
  } catch {
    return {};
  }
}
function keepSeen(tid, list) {
  try {
    localStorage.setItem(KEY(tid), JSON.stringify(Object.fromEntries(list.map((c) => [c.campaign_id, c.submitted]))));
  } catch { /* storage refuses: everything stays new */ }
}

// Phase 8, F9 - "Campaign alerts", by the user's answers of 29 November: the campaigns where someone submitted
// credentials, newest first, up to six, each "name: n submitted, m reported"; the count - in the button's name and its badge - only
// the submissions new since this browser last opened it (a report is shown, never counted). Read with the Overview's
// campaigns read (`sharedCampaigns`: none of its own where the Overview read this round). A disclosure: the button
// (aria-expanded, aria-controls) over a region named by its heading; Escape gives the focus back to the button, a click
// or the focus outside closes it, so does `hold` (a dialog, "Still there?"). An entry is App's `onEntry` - `false` when
// App refused it.
export default function AlertsBell({ tenantId, round, hold, onEntry }) {
  const ids = useId();
  const [open, setOpen] = useState(false);
  const [list, setList] = useState(null);          // the campaigns with a submission
  const [err, setErr] = useState("");
  const [seen, setSeen] = useState(() => seenOf(tenantId));
  const button = useRef(null);
  const wrap = useRef(null);

  // a moment after the Overview, drawn in the same commit, has started its read - so the alerts take that one
  useEffect(() => {
    let live = true;
    setErr("");
    setList(null);
    const later = setTimeout(() => {
      sharedCampaigns(tenantId, round)
        .then((all) => live && setList(all.filter((c) => c.submitted > 0)))
        .catch((e) => live && setErr(e.message));
    }, 0);
    return () => {
      live = false;
      clearTimeout(later);
    };
  }, [tenantId, round]);
  // opened, what it shows is seen - when it comes, if it opened first
  useEffect(() => {
    if (!open || !list) return;
    keepSeen(tenantId, list);
    setSeen(seenOf(tenantId));
  }, [open, list, tenantId]);
  useEffect(() => { if (hold) setOpen(false); }, [hold]);
  useEffect(() => {
    if (!open) return undefined;
    function onKey(e) {
      if (e.key !== "Escape" || !wrap.current?.contains(document.activeElement)) return;
      e.preventDefault();
      setOpen(false);
      button.current?.focus();
    }
    // a press outside it - or the focus anywhere outside it: Tab past its last entry or back past its button, a focus
    // the page moved - closes it, the focus left where it went (A-1: open, it hid what the focus had reached)
    function outside(e) {
      if (!wrap.current?.contains(e.target)) setOpen(false);
    }
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", outside);
    document.addEventListener("focusin", outside);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", outside);
      document.removeEventListener("focusin", outside);
    };
  }, [open]);

  const fresh = (c) => Math.max(0, c.submitted - (Number(seen[c.campaign_id]) || 0));
  const count = (list || []).reduce((n, c) => n + fresh(c), 0);
  // newest first, as the user asked: the read's own order - the server sends the newest first (backend
  // routes_dashboard.py `campaigns`, by `created_at`; the Overview's panel says "most recent first") - F9b
  const shown = (list || []).slice(0, MOST);
  const state = err ? `Couldn't load campaigns: ${err}` : list === null ? "Checking campaigns..."
    : !list.length ? "No submissions to review." : "";
  return (
    <div className="alerts" ref={wrap}>
      <button type="button" ref={button} className="ghost-btn alerts-btn" aria-expanded={open}
              aria-controls={`${ids}-pop`} aria-label={`Campaign alerts${count ? `, ${count} new` : ""}`}
              onClick={() => setOpen((now) => !now)}>
        <Icon name="bell" /><span className="label" aria-hidden="true">Alerts</span>
        {count > 0 && <span className="alerts-badge" aria-hidden="true">{count}</span>}
      </button>
      {open && (
        <div id={`${ids}-pop`} className="alerts-pop panel" role="region" aria-labelledby={`${ids}-title`}>
          <h2 id={`${ids}-title`}>Campaign alerts</h2>
          {/* read, failed, nothing to review: said - put in a moment after the region (Announce, J2) */}
          <Announce role="status" className="alerts-state" text={state} />
          {shown.length > 0 && (
            <ul className="alerts-list">
              {shown.map((c) => (
                <li key={c.campaign_id}>
                  <button type="button" className="link-btn" onClick={() => {
                    setOpen(false);
                    // refused (the Account view holds the page - App's `false`): the focus goes back to the bell,
                    // never with the entry to the page's body (A-14)
                    if (onEntry() === false) button.current?.focus();
                  }}>{`${c.name}: ${c.submitted} submitted, ${c.reported} reported`}</button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
