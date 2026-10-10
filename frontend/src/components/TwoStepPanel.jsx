import React, { useCallback, useEffect, useRef, useState } from "react";
import { getTwoStep, renewRecoveryCodes, replaceConfirm, replaceStart } from "../api.js";
import { useLatest } from "../hooks.js";
import { codesLeftText } from "../twoStep.js";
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
const RENEWED = "Your new recovery codes are in use - the earlier ones no longer work.";
const REPLACED = "Your new authenticator app is in use - the old one and the earlier recovery codes no longer "
  + "work. Your other sign-ins were ended.";

export default function TwoStepPanel({ email }) {
  const [left, setLeft] = useState(null);       // recovery codes left; null: not known (yet)
  const [loadErr, setLoadErr] = useState("");
  const [view, setView] = useState("idle");     // idle | renew | replace | new-app | codes
  const [key, setKey] = useState(null);         // the new app's key ({secret, qr})
  const [codes, setCodes] = useState(null);     // {list, then}: new recovery codes - and what to say once saved
  const [why, setWhy] = useState("");           // why "replace" asks for its first code again
  const [said, setSaid] = useState("");         // what was changed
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

  const renew = async (code) => show(await renewRecoveryCodes(code), RENEWED);
  async function start(code) {
    setKey(await replaceStart(code));
    setView("new-app");
  }
  async function confirm(code) {
    let list;
    try {
      list = await replaceConfirm(code);
    } catch (ex) {
      if (ex.code !== "no_secret") throw ex;
      // the key on screen is not the one waiting any more (the account began
      // this elsewhere too): the first step again, saying why
      setKey(null);
      setWhy(ex.message);
      setView("replace");
      return;
    }
    show(list, REPLACED);
  }

  return (
    <div className="panel fade-in">
      <div className="panel-head"><h2>Two-step sign-in</h2></div>
      {/* live regions present from the start: what appears in them is announced */}
      <div role="status" ref={message} tabIndex={-1} className={said ? "banner banner-ok" : undefined}>{said}</div>
      <div role="alert" className={loadErr ? "banner banner-error" : undefined}>
        {loadErr && `Could not check your recovery codes: ${loadErr}`}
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
            <p>{left !== null ? codesLeftText(left) : loadErr ? "" : "Checking your recovery codes..."}</p>
            {loadErr && <button type="button" className="btn btn-xs" onClick={load}>Try again</button>}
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
                        label="Code the new app shows" submit="Use this app" busyWith="Checking..."
                        work={confirm} onCancel={() => close("replace")}>
                <TwoStepKey secret={key.secret} qr={key.qr} />
              </CodeForm>
            )}
          </>
        )}
      </div>
    </div>
  );
}
