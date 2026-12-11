import React, { useCallback, useEffect, useRef, useState } from "react";
import { UNREAD_CHANGE, getTwoStep, renewRecoveryCodes, replaceCancel, replaceConfirm, replaceStart } from "../api.js";
import { useLatest, useSaid } from "../hooks.js";
import { SHOWN_ONCE, holdSecret } from "../away.js";
import { KEY_GONE, KEY_TRIED_OUT, codesLeftText, keyWaitsUntil } from "../twoStep.js";
import CodeForm from "./CodeForm.jsx";
import RecoveryCodes from "./RecoveryCodes.jsx";
import TwoStepKey from "./TwoStepKey.jsx";

// A signed-in person's own two-step sign-in (Phase 6b, Gate 1 Q3) - the
// Account view. How many recovery codes are left; ten new ones (the earlier
// ones stop working); and moving to another authenticator app - a new phone,
// or a lost one: the new app's key is shown once a code proves who asks (the
// current app's, or a recovery code), and a code the NEW app makes finishes
// it - the old app and the old recovery codes are gone, every other sign-in
// of the account ends. Every change is behind a code (CodeForm): a session
// alone - left open, or stolen - changes nothing. One change at a time.
// While a change is on its way, and while new recovery codes are on screen,
// the panel HOLDS the page (`onHold(true)`): the earlier codes stopped
// working when the server answered and the new ones are shown this once, so
// leaving now would throw them away (review FX2). `asked` counts how often
// something else was asked for meanwhile - each time the panel says why not.
const RENEWED = "Your new recovery codes are in use - the earlier ones no longer work.";
const REPLACED = "Your new authenticator app is in use - the old one and the earlier recovery codes no longer "
  + "work. Your other sign-ins were ended.";
const SAVE_FIRST = "Save your new recovery codes first - they are shown only this once. Then choose "
  + "\"I have saved them\".";
const WAIT = "Your two-step sign-in is being changed - wait for the answer.";

// `titleRef`: a ref the page keeps to the panel's heading, to send the focus
// there when it opens the view for the person (review FX4).
export default function TwoStepPanel({ email, onHold, asked = 0, titleRef }) {
  const ownTitle = useRef(null);
  const title = titleRef || ownTitle;
  const [left, setLeft] = useState(null);       // recovery codes left; null: not known (yet)
  const [loadErr, setLoadErr] = useState("");
  const [view, setView] = useState("idle");     // idle | renew | replace | new-app | codes
  const [key, setKey] = useState(null);         // the new app's key ({secret, qr})
  const [codes, setCodes] = useState(null);     // {list, then}: new recovery codes - and what to say once saved
  const [why, setWhy] = useState("");           // why "replace" asks for its first code again
  const [said, setSaid] = useState("");         // what was changed
  const [working, setWorking] = useState(false);     // a change is on its way
  // new codes were made but their answer could not be read (N1565): the codes the person had no longer work and the new
  // ones were never shown - said where the count is (never the old count) until codes are shown again
  const [lost, setLost] = useState("");
  const [held, sayHeld] = useSaid();            // why nothing else opens right now
  const latest = useLatest();
  const message = useRef(null);
  const codesTitle = useRef(null);
  const launchers = useRef({});
  // a focus move waiting for the next render (the screen changes without a
  // page load: the focus follows it - WCAG 2.4.3)
  const focusNext = useRef(null);
  useEffect(() => {
    const el = focusNext.current?.();
    if (el) {
      el.focus();
      focusNext.current = null;
    }
  });

  const load = useCallback(() => {
    const current = latest();
    setLoadErr("");
    setLeft(null);
    return getTwoStep()
      .then((n) => current() && setLeft(n))
      .catch((e) => current() && setLoadErr(e.message));
  }, [latest]);
  useEffect(() => { load(); }, [load]);

  // the page is held while a change is on its way or its codes are unsaved
  const holding = working ? WAIT : view === "codes" ? SAVE_FIRST : "";
  useEffect(() => {
    onHold?.(!!holding);
    sayHeld("");                    // what was said about the last hold is over
  }, [holding, onHold, sayHeld]);
  useEffect(() => () => onHold?.(false), [onHold]);
  // new recovery codes and the new app's key are shown once: a page the browser gives back from its cache never shows
  // them again - at the return they leave the page and memory (the hold ends with them) and the panel says how to get
  // new ones (Phase 8, G1b - away.js); the rest is shown again once the server confirms the sign-in - its line then
  // takes the focus that was in what went (F58r-1: `message`, returned)
  useEffect(() => {
    if (view !== "codes" && view !== "new-app") return undefined;
    const how = view === "codes" ? "If you did not save them, make new recovery codes."
      : "Change authenticator app again to get a new key.";
    return holdSecret(() => {
      setCodes(null);
      setKey(null);
      setView("idle");
      setSaid(`${SHOWN_ONCE} ${how}`);
      load();
      return message.current;
    });
  }, [view, load]);
  const holdingNow = useRef(holding);
  holdingNow.current = holding;
  useEffect(() => {
    sayHeld(holdingNow.current);
  }, [asked, sayHeld]);
  // a change: the page is held until its answer has been taken in
  async function during(change) {
    setWorking(true);
    try {
      return await change();
    } finally {
      setWorking(false);
    }
  }

  function open(next) {
    setSaid("");
    setWhy("");
    setView(next);
  }
  function close(from) {
    setView("idle");
    focusNext.current = () => launchers.current[from];
  }
  // new recovery codes: shown once, then `then` is said
  function show(list, then) {
    setLost("");
    setCodes({ list, then });
    setKey(null);
    setView("codes");
    focusNext.current = () => codesTitle.current;
  }
  function saved() {
    setSaid(codes.then);
    setCodes(null);
    setView("idle");
    focusNext.current = () => message.current;
    load();
  }

  const renew = (code) => during(async () => {
    let list;
    try {
      list = await renewRecoveryCodes(code);
    } catch (ex) {
      if (ex.code === UNREAD_CHANGE) setLost(ex.message);     // said in the form now, in the panel once it closes
      throw ex;
    }
    show(list, RENEWED);
  });
  const start = (code) => during(async () => {
    setKey(await replaceStart(code));
    setView("new-app");
    load();                         // a recovery code may have begun it: one fewer (review FX7)
  });
  const confirm = (code) => during(async () => {
    let list;
    try {
      list = await replaceConfirm(code);
    } catch (ex) {
      const gone = ex.code === "no_secret" ? KEY_GONE
        : ex.code === "wrong_code" && ex.triesLeft === 0 ? KEY_TRIED_OUT : "";
      if (!gone) throw ex;
      // the key on screen is not waiting any more (its time is up, it took
      // its last wrong code, the account began this elsewhere too): the
      // first step again, saying why
      setKey(null);
      setWhy(gone);
      setView("replace");
      load();                       // ... and what began it elsewhere may have spent one
      return;
    }
    show(list, REPLACED);
  });

  return (
    <div className="panel fade-in">
      <div className="panel-head"><h2 ref={title} tabIndex={-1}>Two-step sign-in</h2></div>
      {/* live regions present from the start: what appears in them is announced */}
      <div role="status" ref={message} tabIndex={-1} className={said ? "banner banner-ok" : undefined}>{said}</div>
      <div role="alert" className={held || loadErr ? "banner banner-error" : undefined}>
        {held || (loadErr && `Could not check your recovery codes: ${loadErr}`)}
      </div>
      <div className="panel-body two-step">
        <p>
          Signing in to this account takes your password and a code from your authenticator app. When the
          phone with the app is not at hand, a recovery code signs you in - each of them once.
        </p>
        {view === "codes" ? (
          <>
            <h3 ref={codesTitle} tabIndex={-1}>Save your new recovery codes</h3>
            <RecoveryCodes codes={codes.list} email={email} onDone={saved} />
          </>
        ) : (
          <>
            <p>{lost ? (view === "renew" ? "" : lost)
              : left !== null ? codesLeftText(left) : loadErr ? "" : "Checking your recovery codes..."}</p>
            {/* it goes when pressed: the focus is handed to the heading first (review FX4) */}
            {loadErr && (
              <button type="button" className="btn btn-xs" onClick={() => { title.current?.focus(); load(); }}>
                Try again
              </button>
            )}
            {view === "idle" && (
              <div className="form-actions">
                <button type="button" className="btn" ref={(el) => { launchers.current.renew = el; }}
                        onClick={() => open("renew")}>Make new recovery codes</button>
                <button type="button" className="btn" ref={(el) => { launchers.current.replace = el; }}
                        onClick={() => open("replace")}>Change authenticator app</button>
              </div>
            )}
            {view === "renew" && (
              <CodeForm title="Make new recovery codes"
                        intro="New codes replace the ones you have now - those stop working."
                        label="Code from your authenticator app" submit="Make new codes" busyWith="Making..."
                        work={renew} onCancel={() => close("renew")} />
            )}
            {view === "replace" && (
              <CodeForm title="Change authenticator app" any said={why}
                        intro="First show that it is you. Your current app keeps working until the new one is set up."
                        label="Code from your current authenticator app, or a recovery code"
                        hint="Without the old phone, type one of your recovery codes - it is used up."
                        submit="Continue" busyWith="Checking..." work={start} onCancel={() => close("replace")} />
            )}
            {view === "new-app" && (
              <CodeForm title="Add the new app"
                        intro="In the new app, add an account and scan this QR code. Your current app keeps working until you finish."
                        label="Code the new app shows" hint={keyWaitsUntil(key.until)}
                        submit="Use this app" busyWith="Checking..."
                        work={confirm} onCancel={() => { replaceCancel(); close("replace"); }}>
                <TwoStepKey secret={key.secret} qr={key.qr} />
              </CodeForm>
            )}
          </>
        )}
      </div>
    </div>
  );
}
