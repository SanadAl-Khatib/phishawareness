import React, { useEffect, useId, useRef, useState } from "react";
import { alertsReads, markCampaignsSeen, seenAfter } from "../api.js";
import { inCover } from "../away.js";
import Announce from "./Announce.jsx";
import { Icon } from "./icons.jsx";

const MOST = 6;
const MOST_MARKED = 50;                 // the mark's bound (backend schemas.py SEEN_MAX_CAMPAIGNS)

// What earlier versions kept on the browser - each organisation's campaigns as this browser had seen them
// (`phish_campaign_alerts_<tid>`). "Seen" is the server's now, per account (N1404): the console removes them when it
// loads - every organisation's, signed in or not (App); storage that refuses is no error.
const OLD_KEY = "phish_campaign_alerts_";
export function forgetOldAlerts() {
  try {
    const keys = [];
    for (let i = 0; i < localStorage.length; i += 1) keys.push(localStorage.key(i));
    for (const key of keys) if (key?.startsWith(OLD_KEY)) localStorage.removeItem(key);
  } catch { /* storage refuses: nothing of it is read any more */ }
}

// What an opening marks as seen (N1404, the manager's N1505): the campaigns it shows, each with the figure it shows;
// then every other campaign of the read whose seen is larger than its figure, with its figure (one that fell is brought
// down, listed or not - so a later rise is new again); at most 50, the shown first. Nothing that is as stored is named:
// an opening with nothing to change sends no mark. `seenOf`: what the account was shown (`seenNow`).
function marksOf(read, shown, seenOf) {
  const showing = new Set(shown.map((c) => c.campaign_id));
  return [
    ...shown.filter((c) => seenOf(c) !== c.submitted),
    ...read.filter((c) => !showing.has(c.campaign_id) && seenOf(c) > c.submitted),
  ].slice(0, MOST_MARKED).map((c) => ({ campaign_id: c.campaign_id, submitted: c.submitted }));
}
// What the account was shown of a campaign: the read's `seen` - or, where a mark of this tab's came since the read was
// given, what the server stores for that mark (N1513), by the figures on show (B4-1, N1724)
const seenNow = (c, marked) => (marked[c.campaign_id] === undefined ? c.seen : seenAfter(c, marked[c.campaign_id]));

// Phase 8, F9 - "Campaign alerts", by the user's answers of 29 November: the campaigns where someone submitted
// credentials, newest first, up to six, each "name: n submitted, m reported"; the count - in the button's name and its
// badge - only the submissions new to THIS ACCOUNT (a report is shown, never counted): what the alerts show less what
// the account was shown, which the server keeps (N1404 = D, the user's answer of 30 Nov; the read's `seen`). Opening
// them marks what they show on the server, with the department the read says its figures count (N1511: the server
// stores nothing for a read made under another department); a mark that fails is said in them, nothing is called
// seen, and the next opening marks again. Read with the Overview's campaigns read - every one it makes anew, the
// Overview shown again too (the fourth browser look's B4-1; `alertsReads`: none of its own where the Overview read this
// round). A disclosure: the button (aria-expanded, aria-controls) over a region named
// by its heading; Escape gives the focus back to the button, a click or the focus outside closes it, so does `hold`
// (a dialog, "Still there?"). An entry is App's `onEntry` - `false` when App refused it.
export default function AlertsBell({ tenantId, round, hold, onEntry }) {
  const ids = useId();
  const [open, setOpen] = useState(false);
  const [opening, setOpening] = useState(0);       // which opening this is: a failed mark is said in its own only
  const [read, setRead] = useState(null);          // the campaigns read: every campaign, with its `seen`
  const [err, setErr] = useState("");
  const [marked, setMarked] = useState({});        // this tab's marks the read may not hold: id -> figure
  // a mark that failed: {text, read, opening} - said for that read and that opening only (the manager's reading of
  // a4905a9): an opening with nothing to mark says nothing, and a mark sent for an older read says nothing under a
  // newer one
  const [markFail, setMarkFail] = useState(null);
  const markedNow = useRef(marked);                // ... as the opening's mark reads it
  markedNow.current = marked;
  const readNow = useRef(read);                    // ... and the read on show, as a mark's answer finds it
  readNow.current = read;
  const button = useRef(null);
  const wrap = useRef(null);

  // a moment after the Overview, drawn in the same commit, has started its read - so the alerts take that one; then
  // every read made anew (the Overview shown again - B4-1), none of their own
  useEffect(() => {
    let live = true;
    let stop = () => {};
    setErr("");
    setRead(null);
    const later = setTimeout(() => {
      stop = alertsReads(tenantId, round, (all) => {
        if (!live) return;
        setErr("");
        setRead(all);
        setMarked({});          // it holds every mark stored before it started; the others are counted in it (api.js)
      }, (e) => live && setErr(e.message));
    }, 0);
    return () => {
      live = false;
      clearTimeout(later);
      stop();
    };
  }, [tenantId, round]);
  // opened, what it shows is marked as seen - when the read comes, if it opened first; once for each opening and read.
  // After a 200 each campaign named counts as seen what the server stores for the mark (N1513: the smaller of its
  // figure and the larger of what it held and the figure sent) - on the read on show, whichever it is: it started
  // before that answer, so it may not hold the mark (B4-1, N1724) - while it is of the department the mark was made
  // under (S56-3: a 200 for another department's figures stored nothing, N1511); and on every read given later that
  // started before it, here or in alerts drawn again (api.js `markCampaignsSeen` keeps it, N1514); a failure is said,
  // and nothing is called seen
  useEffect(() => {
    if (!open || !read) return;
    const seenOf = (c) => seenNow(c, markedNow.current);
    const marks = marksOf(read, read.filter((c) => c.submitted > 0).slice(0, MOST), seenOf);
    if (!marks.length) return;
    // with the department this read says its figures count - one for the whole read (N1511)
    const department = read[0].department;
    markCampaignsSeen(tenantId, marks, department)
      .then(() => {
        if (readNow.current?.[0]?.department !== department) return;
        setMarked((now) => ({ ...now, ...Object.fromEntries(marks.map((c) => [c.campaign_id, c.submitted])) }));
      })
      .catch((e) => setMarkFail({ text: e.message, read, opening }));
  }, [open, read, tenantId, opening]);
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
    // the page moved - closes it, the focus left where it went (A-1: open, it hid what the focus had reached). The
    // cover of a page left is no place outside it (Phase 8, F59b-5): it takes the focus as the page is left (N2416) -
    // the alerts stay open under it, and the entry that had the focus takes it back when the cover goes (away.js)
    function outside(e) {
      if (!wrap.current?.contains(e.target) && !inCover(e.target)) setOpen(false);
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

  // new to this account: what it shows less what it was shown (`seenNow`) - never below 0 (a figure that fell)
  const fresh = (c) => Math.max(0, c.submitted - seenNow(c, marked));
  const list = read && read.filter((c) => c.submitted > 0);      // the campaigns with a submission
  // newest first, as the user asked: the read's own order - the server sends the newest first (backend
  // routes_dashboard.py `campaigns`, by `created_at`; the Overview's panel says "most recent first") - F9b
  const shown = (list || []).slice(0, MOST);
  // counted: only what the list shows - a submission the person could not see there is never announced (R-3, N1134)
  const count = shown.reduce((n, c) => n + fresh(c), 0);
  const failed = markFail && markFail.read === read && markFail.opening === opening ? markFail.text : "";
  const state = err ? `Couldn't load campaigns: ${err}` : list === null ? "Checking campaigns..."
    : !list.length ? "No submissions to review."
    : failed ? `Couldn't mark these as seen: ${failed} They stay new until you open the alerts again.` : "";
  return (
    <div className="alerts" ref={wrap}>
      <button type="button" ref={button} className="ghost-btn alerts-btn" aria-expanded={open}
              aria-controls={`${ids}-pop`} aria-label={`Campaign alerts${count ? `, ${count} new` : ""}`}
              onClick={() => {
                if (!open) setOpening((n) => n + 1);
                setOpen(!open);
              }}>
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
