import React, { useCallback, useEffect, useRef, useState } from "react";
import { endSignIn, getSecurity } from "../api.js";
import { focusIsStill, useLatest } from "../hooks.js";
import { appOf, browserOf, lookupSaid, networkOf, outsideOf, timesOf, whereOf } from "../signIns.js";
import { localDateTime } from "../time.js";
import ForgetDevice from "./ForgetDevice.jsx";
import IpinfoCredit from "./IpinfoCredit.jsx";
import WasntMe from "./WasntMe.jsx";

// A signed-in person's own Security page (Phase 7a, N17) - the Account view,
// every role. What signed in to the account in the last 90 days and from
// where: the running sign-ins (this one marked), the ones waiting for their
// code (someone typed the password), the devices, the completed sign-ins,
// what the sign-in watch noticed and the wrong passwords per minute (Gate 1
// Q5) - each list the server's newest 100. Another sign-in can be ended (one
// click) and a device forgotten (it asks first - ForgetDevice, Gate 2 C3);
// "This wasn't me" takes every way in away (WasntMe).
// None asks for a code of its own (N11): these only take access away. On a
// network this sign-in has not used they wait for the code like every request
// (the user's Gate 2 answer A2 - api.js asks, then sends them again once).
// `role`: the person's (WasntMe says who is told).
// Phase 7b (N195, N205, N339): each event says where its network was - the
// registries' answer, the lookup service's when it differs (then the page
// carries IPinfo's credit line) - and, from outside the trusted countries,
// what was outside.
// the sign-in watch's events (backend models.SignInEventKind) in words
const NOTICED = {
  new_device: "Signed in from a new device",
  new_network: "Signed in from a new network",
  copied_device: "Signed in with a device cookie copied from another browser",
  tries_used_up: "Your password was typed, then too many wrong codes",
  code_lock: "Code checks were locked after too many wrong codes",
  different_browser: "A sign-in was used from another browser and was ended",
  network_code_failed: "Wrong codes were typed from a new network - the sign-in was ended",
  wasnt_me: "You said a sign-in wasn't you",
  wasnt_me_mail_failed: "The link to choose a new password could not be sent",      // FX27 (the portal's words)
  device_forgotten: "A device was forgotten",
  unfinished: "Your password was typed - then the sign-in stopped",
  bad_code: "Your password was typed - then a wrong code",
  network_paused: "Your sign-in was asked for the code on a new network",
  heavy_guessing: "Many wrong passwords within an hour",
  // Phase 7b (N189, N190)
  outside_country: "Signed in from outside the countries your organisation trusts",
  blocked_country: "Stopped: a sign-in from outside the countries your organisation trusts",
};
const NOTICED_ELSE = "Something about your sign-ins was noticed";        // a kind of a later version
// How a country event came about (W1, N508 - the emails' words): "session" - a running session's request from
// outside; "late" - the lookup service's answer after the registry files had let it through; else NOTICED's.
const NOTICED_HOW = {
  outside_country: {
    session: "Your signed-in account was used from outside the countries your organisation trusts",
    late: "Let in by the registry files, then placed outside the countries your organisation trusts by the lookup "
      + "service" },
  blocked_country: {
    session: "Your signed-in account was refused on a network outside the countries your organisation trusts",
    late: "Let in by the registry files, then refused - the lookup service placed it outside the countries your "
      + "organisation trusts" },
};
// an event's network, said where it was (Phase 7b): "" when nothing is known
const whereAll = (row) => [whereOf(row.country), outsideOf(row.country)].filter(Boolean).map((s) => ` ${s}`).join("");
// an unfinished sign-in the server says can still be completed (`waiting`, Gate 2 G2-F 2) has not
// stopped - it stands under "Waiting for a code"; a row without the field reads as before
const NOTICED_WAITING = "Your password was typed - the sign-in is waiting for its code";
const noticed = (row) => (row.kind === "unfinished" && row.waiting === true ? NOTICED_WAITING
  : NOTICED_HOW[row.kind]?.[row.how] || NOTICED[row.kind] || NOTICED_ELSE);
// why a completed sign-in no longer works (backend sessions.why_ended)
const ENDED = {
  signed_out: "Signed out.",
  idle: "Ended after a while without activity.",
  expired: "Ended - a sign-in lasts a limited time.",
  signed_in_elsewhere: "Ended by a newer sign-in.",
  password_changed: "Ended - the password was changed.",
  access_changed: "Ended - the account's access was changed.",
  removed: "Ended - the account was disabled or removed.",
  different_browser: "Ended - it was used from another browser.",
  reported: "Ended - you said a sign-in wasn't you.",
  ended_by_owner: "Ended from this page.",
  network_code_failed: "Ended - wrong codes from a new network.",
};
const ENDED_OK = "That sign-in has ended.";
const FORGOTTEN_OK = "That device is forgotten. Its next sign-in counts as a new device.";

const at = localDateTime;
// a device row's own words - its list item and the Forget dialog say the same
const deviceTitle = (row) => `${browserOf(row, true)} - ${appOf(row)}`;
const deviceDetail = (row) => `Last seen ${at(row.last_seen_at)}, ${networkOf(row)}. First seen ${at(row.first_seen_at)}.`;

// One list of the page, with what it shows when there is nothing in it.
function Section({ id, title, hint, empty, rows, children }) {
  return (
    <section aria-labelledby={id}>
      <h3 id={id}>{title}</h3>
      {hint && <p className="sec-hint">{hint}</p>}
      {rows.length ? <ul className="sec-list" role="list">{children}</ul> : <p className="sec-empty">{empty}</p>}
    </section>
  );
}
// One row: what it is, where it came from - and its button, described by them.
function Item({ id, title, detail, children }) {
  return (
    <li className="sec-item">
      <div className="sec-what" id={id}><strong>{title}</strong>{" "}<span className="dim">{detail}</span></div>
      {children}
    </li>
  );
}

export default function SecurityPanel({ role }) {
  const [page, setPage] = useState(null);       // the six lists; null: not loaded (yet)
  const [loadErr, setLoadErr] = useState("");
  const [said, setSaid] = useState("");         // what was done
  const [err, setErr] = useState("");           // why it was not
  const [rowBusy, setRowBusy] = useState("");   // "<action>:<id>" on its way - one at a time
  const [asking, setAsking] = useState(false);  // the "This wasn't me" dialog is open
  const [forgetting, setForgetting] = useState(null);   // the device Forget asks about (Gate 2 C3)
  const forgetFrom = useRef(null);              // its row's Forget button
  const latest = useLatest();
  const heading = useRef(null);
  const message = useRef(null);
  const problem = useRef(null);

  // A read that fails takes the lists away - the lists as they were are never drawn as if they were current - and
  // is said, with Try again (review FX110, N727). `later`: the caller says the failure itself, next to its own
  // sentence and in the same render (the alert line takes its words once) - it gets the failure's words back.
  const load = useCallback((later = false) => {
    const current = latest();
    setLoadErr("");
    return getSecurity()
      .then((lists) => {
        if (current()) setPage(lists);
        return "";
      })
      .catch((e) => {
        if (!current()) return "";
        if (!later) {
          setPage(null);
          setLoadErr(e.message);
        }
        return e.message;
      });
  }, [latest]);
  // a failed read said by its caller, next to its own sentence (`later` above)
  const failedRead = (failed) => {
    if (!failed) return;
    setPage(null);
    setLoadErr(failed);
  };
  useEffect(() => { load(); }, [load]);

  // A row's action: the lists again once it is done - its row is gone, so the
  // focus goes to what was said (unless the person has moved it meanwhile). A
  // refusal is said and the focus goes to it; one that ended meanwhile (404)
  // brings the lists again too - first, so that the alert line takes the refusal
  // and a failed read together, once (FX110). (A 401 has signed the console out - api.js.)
  async function act(key, work, done) {
    if (rowBusy) return;
    const from = document.activeElement;
    setRowBusy(key);
    setSaid("");
    setErr("");
    try {
      await work();
    } catch (ex) {
      if (ex.status === 404) failedRead(await load(true));
      setErr(ex.message);
      setRowBusy("");
      if (focusIsStill(from)) problem.current?.focus();
      return;
    }
    await load();
    setRowBusy("");
    setSaid(done);
    if (focusIsStill(from)) message.current?.focus();
  }
  const end = (row) => act(`end:${row.id}`, () => endSignIn(row.id), ENDED_OK);
  // Forget asks first (Gate 2 C3 - ForgetDevice); not while another action is on its way
  const forget = (row) => {
    if (rowBusy) return;
    forgetFrom.current = document.activeElement;
    setForgetting(row);
  };
  // its dialog's answer: the dialog goes first (its focus back on the Forget button),
  // then the lists again - the row is gone, so the focus goes to what was said
  async function forgotten() {
    const from = forgetFrom.current;
    setForgetting(null);
    setSaid("");
    setErr("");
    await load();
    setSaid(FORGOTTEN_OK);
    if (focusIsStill(from)) message.current?.focus();
  }
  async function gone(sentence) {
    const from = forgetFrom.current;
    setForgetting(null);
    setSaid("");
    setErr("");
    failedRead(await load(true));
    setErr(sentence);                 // after the lists: with a failed read, said together, once (FX110)
    if (focusIsStill(from)) problem.current?.focus();
  }
  const button = (key, label, busyLabel, onClick, describedBy) => (
    <button type="button" className="btn btn-xs" onClick={onClick} aria-describedby={describedBy}
            aria-disabled={rowBusy ? true : undefined}>
      {rowBusy === key ? busyLabel : label}
    </button>
  );

  const problemText = [err, loadErr && `Could not load your sign-ins: ${loadErr}`].filter(Boolean).join(" ");
  return (
    <div className="panel fade-in sec-panel">
      <div className="panel-head"><h2 ref={heading} tabIndex={-1}>Security</h2></div>
      {/* live regions present from the start: what appears in them is announced */}
      <div role="status" ref={message} tabIndex={-1} className={said ? "banner banner-ok" : undefined}>{said}</div>
      <div role="alert" ref={problem} tabIndex={-1} className={problemText ? "banner banner-error" : undefined}>
        {problemText}
      </div>
      <div className="panel-body security">
        <p>What signed in to your account in the last 90 days, from where, and what was noticed.</p>
        <div className="sec-report">
          <p>If something here wasn&apos;t you, choose &quot;This wasn&apos;t me&quot;.</p>
          <button type="button" className="btn btn-danger" onClick={() => setAsking(true)}>This wasn&apos;t me</button>
        </div>
        {/* it goes when pressed: the focus is handed to the heading first (review FX4) */}
        {loadErr && (
          <button type="button" className="btn btn-xs" onClick={() => { heading.current?.focus(); load(); }}>
            Try again
          </button>
        )}
        {!page ? (
          !loadErr && <div className="center-msg"><span className="spinner" />Loading...</div>
        ) : (
          <>
            <Section id="sec-now" title="Signed in now" rows={page.sessions} empty="No sign-in is running."
                     hint="End a sign-in you do not know. This one ends when you sign out.">
              {page.sessions.map((row) => (
                <Item key={row.id} id={`sec-now-${row.id}`}
                      title={`${appOf(row)}${row.this_one ? " - this sign-in" : ""}`}
                      detail={`${browserOf(row, true)}, ${networkOf(row)}. Signed in ${at(row.signed_in_at)}, `
                              + `last used ${at(row.last_seen_at)}.`}>
                  {!row.this_one && button(`end:${row.id}`, "End", "Ending...", () => end(row), `sec-now-${row.id}`)}
                </Item>
              ))}
            </Section>
            <Section id="sec-waiting" title="Waiting for a code" rows={page.unfinished}
                     empty="No sign-in is waiting for a code."
                     hint={"The password was typed, the code not yet. If that wasn't you, someone knows your "
                           + "password: end it, then choose \"This wasn't me\"."}>
              {page.unfinished.map((row) => (
                <Item key={row.id} id={`sec-waiting-${row.id}`} title={`${appOf(row)} - waiting for the code`}
                      detail={`${browserOf(row, true)}, ${networkOf(row)}. Password typed ${at(row.started_at)}.`}>
                  {button(`end:${row.id}`, "End", "Ending...", () => end(row), `sec-waiting-${row.id}`)}
                </Item>
              ))}
            </Section>
            <Section id="sec-devices" title="Devices" rows={page.devices} empty="No devices in the last 90 days."
                     hint={"Browsers your account signed in from. A forgotten device counts as new at its next "
                           + "sign-in, and you get an email about it."}>
              {page.devices.map((row) => (
                <Item key={row.id} id={`sec-device-${row.id}`} title={deviceTitle(row)} detail={deviceDetail(row)}>
                  {button(`forget:${row.id}`, "Forget", "Forgetting...", () => forget(row), `sec-device-${row.id}`)}
                </Item>
              ))}
            </Section>
            <Section id="sec-sign-ins" title="Sign-ins" rows={page.sign_ins} empty="No sign-ins in the last 90 days.">
              {page.sign_ins.map((row, i) => (
                <Item key={i} title={`${appOf(row)} - ${at(row.at)}`}
                      detail={`${browserOf(row, true)}, ${networkOf(row)}. `
                              + `${row.ended ? ENDED[row.ended] || "Ended." : "Still signed in."}`} />
              ))}
            </Section>
            <Section id="sec-noticed" title="What was noticed" rows={page.events}
                     empty="Nothing was noticed in the last 90 days.">
              {page.events.map((row, i) => (
                <Item key={i} title={`${noticed(row)}${timesOf(row)}`}
                      detail={`${appOf(row)}, ${browserOf(row)}, ${networkOf(row)}. ${at(row.at)}.${whereAll(row)}`} />
              ))}
            </Section>
            {page.events.some((row) => lookupSaid(row.country)) && <IpinfoCredit />}
            <Section id="sec-wrong" title="Wrong passwords" rows={page.wrong_passwords}
                     empty="No wrong passwords in the last 90 days."
                     hint="Counted per minute. A few are usually typing slips; many can mean someone is guessing.">
              {page.wrong_passwords.map((row, i) => (
                <Item key={i} title={row.count === 1 ? "1 wrong password" : `${row.count} wrong passwords`}
                      detail={`${appOf(row)}, from ${browserOf(row)}, ${networkOf(row)}. ${at(row.at)}.`} />
              ))}
            </Section>
          </>
        )}
      </div>
      {asking && <WasntMe role={role} onCancel={() => setAsking(false)} />}
      {forgetting && (
        <ForgetDevice id={forgetting.id} title={deviceTitle(forgetting)} detail={deviceDetail(forgetting)}
                      onCancel={() => setForgetting(null)} onDone={forgotten} onGone={gone} />
      )}
    </div>
  );
}
