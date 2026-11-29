import React, { useCallback, useEffect, useRef, useState } from "react";
import { getReview } from "../api.js";
import { focusIsStill, useLatest } from "../hooks.js";
import {
  appOf, browserOf, countryName, countryNames, lookupSaid, networkOf, outsideOf, timesOf, whereOf,
} from "../signIns.js";
import { lastDayOf } from "../orgDays.js";
import { localDateTime } from "../time.js";
import AllowUntil from "./AllowUntil.jsx";
import IpinfoCredit from "./IpinfoCredit.jsx";
import MarkReviewed from "./MarkReviewed.jsx";
import RemoveAllowance from "./RemoveAllowance.jsx";

// The administrators' "To review" list (Phase 7a, N20; Gate 1 Q2, Q4 (a), Q5) -
// a tab of its own for organisation administrators and the super
// administrator (it needs no organisation open). What the sign-in watch put
// on the list about the accounts they look after (the server decides which -
// backend routes_review.py): a sign-in that stopped after the password, the
// high-risk events (marked), heavy guessing - of the last 90 days, newest
// first; and the reviewed ones, with who, when and the note. An entry stays
// until an administrator marks it reviewed (MarkReviewed). `role`: the
// viewer's - the super administrator sees whose organisation each entry is.
// Phase 7b (N191, N212-N214, N339): each entry says where its network was -
// the registries' answer, the lookup service's when it differs (then the list
// carries IPinfo's credit line) and, at a country event, what was outside the
// trusted countries; a sign-in Block stopped has "Allow until" (AllowUntil),
// in every list; each entry carries its active allowances, each with Remove
// (RemoveAllowance) - and the entries an allowance is active on have a list
// of their own (Allowed).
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
  // Phase 7b (N189, N190)
  outside_country: "Signed in from outside the trusted countries",
  blocked_country: "Stopped: a sign-in from outside the trusted countries",
};
const ABOUT_ELSE = "Something about the account's sign-ins was noticed";       // a kind of a later version
// How a country entry came about (the browser check's W1, N508 - the emails' words): a running session's request
// from outside ("session": it did not sign in there), or the lookup service's answer after the registry files had
// let it through ("late": its sign-in was not stopped); "sign_in", or none: ABOUT's words.
const ABOUT_HOW = {
  outside_country: {
    session: "A signed-in account was used from outside the trusted countries",
    late: "Let in by the registry files, then placed outside the trusted countries by the lookup service" },
  blocked_country: {
    session: "A signed-in account was refused on a network outside the trusted countries",
    late: "Let in by the registry files, then refused - the lookup service placed it outside the trusted countries" },
};
const ROLES = { org_admin: "Organisation admin", operator: "Operator", dept_viewer: "Department viewer" };
const LISTS = { open: "Waiting for review", reviewed: "Reviewed", allowed: "Allowed" };
const EMPTY = { open: "Nothing waits for your review.", reviewed: "Nothing was reviewed in the last 90 days.",
                allowed: "No allowance is active now." };
const MARKED = "Marked as reviewed. It is on the Reviewed list now.";
const ALLOWED = "Allowed. While it lasts, the entry is on the Allowed list - with Remove.";
const REMOVED = "Removed. From the next sign-in or request it lets nothing through; the person is told.";
const at = localDateTime;
const what = (e) => `${ABOUT_HOW[e.kind]?.[e.how] || ABOUT[e.kind] || ABOUT_ELSE}${timesOf(e)}`;
// An allowance's end in the words of the dialog and the emails (review FX34 W4, N504): "until the end of 28
// November 2026" - the last day of it, by its entry's organisation's time zone, which the list says (review FX66,
// N507: UTC when it names none, or one this browser does not know).
const allowedOf = (a, zone) => `Allowed from ${a.scope === "any" ? "any country" : countryNames((a.countries || [])
  .map(countryName))} until the end of ${lastDayOf(a.until, zone)} - by ${a.granted_by}.`;

export default function ReviewList({ role }) {
  const superAdmin = role === "super_admin";
  const [state, setState] = useState("open");       // which list: open | reviewed
  const [entries, setEntries] = useState(null);     // null: not loaded (yet)
  const [loadErr, setLoadErr] = useState("");
  const [said, setSaid] = useState("");
  const [err, setErr] = useState("");
  const [marking, setMarking] = useState(null);     // the entry the dialog is about
  const [allowing, setAllowing] = useState(null);   // ... "Allow until" is about
  const [removing, setRemoving] = useState(null);   // {entry, allowance} Remove is about
  const latest = useLatest();
  const heading = useRef(null);
  const message = useRef(null);
  const problem = useRef(null);
  const markFrom = useRef(null);                    // the entry's button that opened a dialog

  // `later`: the caller says a failed read itself, next to its own sentence and in the same render (the alert line
  // takes its words once - review FX110, N726); it gets the failure's words back ("" when the read worked).
  const load = useCallback((which, later = false) => {
    const current = latest();
    setLoadErr("");
    return getReview(which)
      .then((list) => {
        if (current()) setEntries(list);
        return "";
      })
      .catch((e) => {
        if (!current()) return "";
        if (!later) setLoadErr(e.message);
        return e.message;
      });
  }, [latest]);
  useEffect(() => { load(state); }, [load, state]);

  function show(which) {
    if (which === state) return;
    setEntries(null);
    setSaid("");
    setErr("");
    setState(which);
  }
  function ask(open) {
    markFrom.current = document.activeElement;
    setSaid("");
    setErr("");
    open();
  }
  // The dialog goes - the focus is back on the entry's button, which goes too
  // once the list is read again: then the focus goes to what was said (unless
  // the person has moved it meanwhile).
  async function after(reviewedNow, sentence) {
    setMarking(null);
    setAllowing(null);
    setRemoving(null);
    const failed = await load(state, true);
    // a failed read takes the list away - the list as it was is never drawn as if it were current - and is said
    // with the sentence, in the same render (review FX110, N726)
    if (failed) {
      setEntries(null);
      setLoadErr(failed);
    }
    if (reviewedNow) setSaid(sentence);
    else setErr(sentence);
    if (focusIsStill(markFrom.current)) (reviewedNow ? message : problem).current?.focus();
  }

  const detail = (e) => `${superAdmin && e.organisation ? `${e.organisation}, ` : ""}${ROLES[e.role] || e.role}. `
    + `${appOf(e)}, ${browserOf(e)}, ${networkOf(e)}. ${at(e.at)}.`;
  const reviewed = (e) => `Reviewed by ${e.reviewed_by || "an administrator"}, ${at(e.reviewed_at)}.`
    + `${e.note ? ` Note: ${e.note}` : ""}`;
  const problemText = [err, loadErr && `Could not load the list: ${loadErr}`].filter(Boolean).join(" ");
  return (
    <div className="panel fade-in">
      {/* not the view's name again - the h1 says "To review" (RA9) */}
      <div className="panel-head"><h2 ref={heading} tabIndex={-1}>What the sign-in watch noticed</h2></div>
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
                      {whereOf(e.country) && <>{" "}<span className="dim">{whereOf(e.country)}</span></>}
                      {outsideOf(e.country) && <>{" "}<span className="dim">{outsideOf(e.country)}</span></>}
                      {e.reviewed_at && <>{" "}<span className="dim">{reviewed(e)}</span></>}
                    </div>
                    {state === "open" && (
                      <button type="button" className="btn btn-xs" aria-describedby={`review-${e.id}`}
                              onClick={() => ask(() => setMarking(e))}>
                        Mark reviewed
                      </button>
                    )}
                    {e.kind === "blocked_country" && (
                      <button type="button" className="btn btn-xs" aria-describedby={`review-${e.id}`}
                              onClick={() => ask(() => setAllowing(e))}>
                        Allow until
                      </button>
                    )}
                    {/* after the entry's words, which describe its buttons: not in them (review FX44, N461) */}
                    {(e.allowances || []).length > 0 && (
                      <ul className="allowances" role="list">
                        {e.allowances.map((a) => (
                          <li key={a.id}>
                            <span id={`allowance-${a.id}`}>{allowedOf(a, e.time_zone)}</span>{" "}
                            <button type="button" className="btn btn-xs" aria-describedby={`allowance-${a.id}`}
                                    onClick={() => ask(() => setRemoving({ entry: e, allowance: a }))}>
                              Remove
                            </button>
                          </li>
                        ))}
                      </ul>
                    )}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="sec-empty">{EMPTY[state]}</p>
            )}
            {entries.some((e) => lookupSaid(e.country)) && <IpinfoCredit />}
          </section>
        )}
      </div>
      {marking && (
        <MarkReviewed key={marking.id} entry={marking} summary={`${what(marking)} - ${marking.account}, ${at(marking.at)}.`}
                      onDone={() => after(true, MARKED)} onGone={(sentence) => after(false, sentence)}
                      onCancel={() => setMarking(null)} />
      )}
      {allowing && (
        <AllowUntil key={allowing.id} entry={allowing}
                    summary={`${what(allowing)} - ${allowing.account}, ${at(allowing.at)}.`}
                    onDone={() => after(true, ALLOWED)} onGone={(sentence) => after(false, sentence)}
                    onUnread={(sentence) => after(false, sentence)}
                    onCancel={() => setAllowing(null)} />
      )}
      {removing && (
        <RemoveAllowance key={removing.allowance.id} allowance={removing.allowance} account={removing.entry.account}
                         said={allowedOf(removing.allowance, removing.entry.time_zone)}
                         onDone={() => after(true, REMOVED)} onGone={(sentence) => after(false, sentence)}
                         onCancel={() => setRemoving(null)} />
      )}
    </div>
  );
}
