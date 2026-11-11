import React, { useCallback, useEffect, useRef, useState } from "react";
import { getReview } from "../api.js";
import { focusIsStill, useLatest } from "../hooks.js";
import { appOf, browserOf, networkOf, timesOf } from "../signIns.js";
import { localDateTime } from "../time.js";
import MarkReviewed from "./MarkReviewed.jsx";

// The administrators' "To review" list (Phase 7a, N20; Gate 1 Q2, Q4 (a), Q5) -
// a tab of its own for organisation administrators and the super
// administrator (it needs no organisation open). What the sign-in watch put
// on the list about the accounts they look after (the server decides which -
// backend routes_review.py): a sign-in that stopped after the password, the
// high-risk events (marked), heavy guessing - of the last 90 days, newest
// first; and the reviewed ones, with who, when and the note. An entry stays
// until an administrator marks it reviewed (MarkReviewed). `role`: the
// viewer's - the super administrator sees whose organisation each entry is.
const ABOUT = {
  new_device: "Signed in from a new device",
  new_network: "Signed in from a new network",
  copied_device: "Signed in with a device cookie copied from another browser",
  tries_used_up: "The password was typed, then too many wrong codes",
  code_lock: "Code checks were locked after too many wrong codes",
  different_browser: "A sign-in was used from another browser and was ended",
  network_code_failed: "Wrong codes were typed from a new network - the sign-in was ended",
  wasnt_me: "They said a sign-in wasn't them",
  // FX27 (the portal's words)
  wasnt_me_mail_failed: "They said a sign-in wasn't them - the link to choose a new password could not be sent",
  device_forgotten: "A device was forgotten",
  unfinished: "The password was typed - then the sign-in stopped",
  bad_code: "The password was typed - then a wrong code",
  network_paused: "A sign-in was asked for the code on a new network",
  heavy_guessing: "Many wrong passwords within an hour",
};
const ABOUT_ELSE = "Something about the account's sign-ins was noticed";       // a kind of a later version
const ROLES = { org_admin: "Organisation admin", operator: "Operator", dept_viewer: "Department viewer" };
const LISTS = { open: "Waiting for review", reviewed: "Reviewed" };
const EMPTY = { open: "Nothing waits for your review.", reviewed: "Nothing was reviewed in the last 90 days." };
const MARKED = "Marked as reviewed. It is on the Reviewed list now.";
const at = localDateTime;
const what = (e) => `${ABOUT[e.kind] || ABOUT_ELSE}${timesOf(e)}`;

export default function ReviewList({ role }) {
  const superAdmin = role === "super_admin";
  const [state, setState] = useState("open");       // which list: open | reviewed
  const [entries, setEntries] = useState(null);     // null: not loaded (yet)
  const [loadErr, setLoadErr] = useState("");
  const [said, setSaid] = useState("");
  const [err, setErr] = useState("");
  const [marking, setMarking] = useState(null);     // the entry the dialog is about
  const latest = useLatest();
  const heading = useRef(null);
  const message = useRef(null);
  const problem = useRef(null);
  const markFrom = useRef(null);                    // the entry's button that opened the dialog

  const load = useCallback((which) => {
    const current = latest();
    setLoadErr("");
    return getReview(which)
      .then((list) => current() && setEntries(list))
      .catch((e) => current() && setLoadErr(e.message));
  }, [latest]);
  useEffect(() => { load(state); }, [load, state]);

  function show(which) {
    if (which === state) return;
    setEntries(null);
    setSaid("");
    setErr("");
    setState(which);
  }
  function ask(entry) {
    markFrom.current = document.activeElement;
    setSaid("");
    setErr("");
    setMarking(entry);
  }
  // The dialog goes - the focus is back on the entry's button, which goes too
  // once the list is read again: then the focus goes to what was said (unless
  // the person has moved it meanwhile).
  async function after(reviewedNow, sentence) {
    setMarking(null);
    await load(state);
    if (reviewedNow) setSaid(sentence);
    else setErr(sentence);
    if (focusIsStill(markFrom.current)) (reviewedNow ? message : problem).current?.focus();
  }

  const detail = (e) => `${superAdmin && e.organisation ? `${e.organisation}, ` : ""}${ROLES[e.role] || e.role}. `
    + `${appOf(e)}, ${browserOf(e)}, ${networkOf(e)}. ${at(e.at)}.`;
  const reviewed = (e) => `Reviewed by ${e.reviewed_by || "an administrator"}, ${at(e.reviewed_at)}.`
    + `${e.note ? ` Note: ${e.note}` : ""}`;
  const problemText = err || (loadErr && `Could not load the list: ${loadErr}`);
  return (
    <div className="panel fade-in">
      <div className="panel-head"><h2 ref={heading} tabIndex={-1}>To review</h2></div>
      {/* live regions present from the start: what appears in them is announced */}
      <div role="status" ref={message} tabIndex={-1} className={said ? "banner banner-ok" : undefined}>{said}</div>
      <div role="alert" ref={problem} tabIndex={-1} className={problemText ? "banner banner-error" : undefined}>
        {problemText}
      </div>
      <div className="panel-body security">
        <p>
          What the sign-in watch noticed about the accounts you look after, in the last 90 days. Look into each
          entry - ask the person whether it was them - then mark it reviewed.
        </p>
        <p>
          {superAdmin ? "You see the organisation administrators' own accounts, and every account of an "
                        + "organisation with no other active administrator."
                      : "You see your organisation's accounts, but not your own."}
        </p>
        <div className="section-actions" role="group" aria-label="Which entries">
          {Object.entries(LISTS).map(([key, label]) => (
            <button key={key} type="button" className={`admin-tab ${state === key ? "active" : ""}`}
                    aria-pressed={state === key} onClick={() => show(key)}>
              {label}
            </button>
          ))}
        </div>
        {/* it goes when pressed: the focus is handed to the heading first (review FX4) */}
        {loadErr && (
          <button type="button" className="btn btn-xs" onClick={() => { heading.current?.focus(); load(state); }}>
            Try again
          </button>
        )}
        {!entries ? (
          !loadErr && <div className="center-msg"><span className="spinner" />Loading...</div>
        ) : (
          <section aria-labelledby="review-list">
            <h3 id="review-list">{LISTS[state]}</h3>
            {entries.length ? (
              <ul className="sec-list" role="list">
                {entries.map((e) => (
                  <li key={e.id} className="sec-item">
                    <div className="sec-what" id={`review-${e.id}`}>
                      <strong>{e.account}{e.high && <>{" "}<span className="tag high-risk">High risk</span></>}</strong>
                      {" "}<span>{what(e)}</span>
                      {" "}<span className="dim">{detail(e)}</span>
                      {e.reviewed_at && <>{" "}<span className="dim">{reviewed(e)}</span></>}
                    </div>
                    {state === "open" && (
                      <button type="button" className="btn btn-xs" aria-describedby={`review-${e.id}`}
                              onClick={() => ask(e)}>
                        Mark reviewed
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="sec-empty">{EMPTY[state]}</p>
            )}
          </section>
        )}
      </div>
      {marking && (
        <MarkReviewed key={marking.id} entry={marking} summary={`${what(marking)} - ${marking.account}, ${at(marking.at)}.`}
                      onDone={() => after(true, MARKED)} onGone={(sentence) => after(false, sentence)}
                      onCancel={() => setMarking(null)} />
      )}
    </div>
  );
}
