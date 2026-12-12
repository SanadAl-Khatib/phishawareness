import React, { useCallback, useEffect, useState } from "react";
import { hasUnfinishedSignIn, sessionProof, setupStatus, signInState, signOutLeftYes, whoseSessionNow }
  from "../api.js";
import { LEFT_CODES, LEFT_CODES_IN, LEFT_TEXT, holdSecret, leftSays } from "../away.js";
import { useLatest } from "../hooks.js";
import AuthCard from "./AuthCard.jsx";
import CodeStep from "./CodeStep.jsx";
import ForgotPassword from "./ForgotPassword.jsx";
import Login from "./Login.jsx";
import RecoveryCodes from "./RecoveryCodes.jsx";
import SetUpTwoStep from "./SetUpTwoStep.jsx";
import Setup from "./Setup.jsx";
import SignedOut from "./SignedOut.jsx";

// the codes screen: another tab signed in to another account meanwhile - the
// browser's session is that one now, and it is left alone (review FX8) - or
// this sign-in has ended meanwhile
const OTHER_ACCOUNT = "Another account was signed in in this browser meanwhile, so this one cannot open here. "
  + "Two-step sign-in is set up - sign in again with your password and a code.";
const SET_UP_ENDED = "Two-step sign-in is set up, but this sign-in has ended - sign in again with your password "
  + "and a code.";

// Everything a signed-out visitor can reach. On arrival the server says
// whether it still needs first-run setup (or a recovery is open): then the
// setup screen, otherwise sign-in. When it cannot be asked (not up yet, rate
// limited) the visitor is told and chooses: ask again, or sign in - a new
// install must not end on a sign-in nobody can pass (review FX7).
// "Forgot password?" hangs off sign-in; the typed address travels between
// the screens. `arrival` ({email, notice}): an account link was just used -
// straight to sign-in with that address. `ended` ({code, detail, where,
// email}): the server ended the session - first say why (SignedOut); "Sign
// in again" then asks the server as a first visit does (a recovery may need
// setup again).
//
// A sign-in has two steps (Phase 6b): after a right password comes the
// authenticator's code ("code"), or - for an account without an authenticator
// - setting two-step sign-in up ("set_up") and then its recovery codes
// ("codes"); only then `onSession(profile, {recoveryCodesLeft})` opens the
// console. A browser that arrives in the middle of a sign-in (a reload) goes
// on at its second step.
export default function Entrance({ onSession, arrival = null, ended = null }) {
  const [mode, setMode] = useState(arrival ? "signin" : ended ? "ended" : "checking");
  const [email, setEmail] = useState(arrival?.email || ended?.email || "");
  const [notice, setNotice] = useState({ text: arrival?.notice || "", kind: "ok" });
  const [checkErr, setCheckErr] = useState("");
  const [step, setStep] = useState(null);       // the unfinished sign-in: {next, email, expires_at}
  // {profile, codes, proof}: set up - the codes still to be saved; `proof`: the CSRF value of the session the set-up's
  // yes set, read as its answer came (api.js sessionProof)
  const [setUp, setSetUp] = useState(null);
  const latest = useLatest();
  // a sign-in not finished shows a value shown only once - the two-step key, the recovery codes: a page the browser
  // gives back from its cache never shows it again - covered for good, "Start again" (Phase 8, G1b - away.js); at
  // the return it leaves the page and memory (SetUpTwoStep's key goes with it). The cover says each one's way on
  // (N2402): the set-up - Start again; the codes - never saved, made again under Account.
  // N2418 (the security review's S59b-1): the codes go with the session their yes set - nobody would see it or sign it
  // out (no profile is stored before "I have saved them"): signed out at once, quietly, as that account, with that
  // answer's proof and the late yes's tries (api.js signOutLeftYes); refused or unanswered, the cover says the browser
  // is still signed in to it
  useEffect(() => {
    if (mode !== "set_up" && mode !== "codes") return undefined;
    const shown = mode === "codes" ? setUp : null;          // the codes on show, and whose session
    return holdSecret(() => {
      setMode("signin");
      setSetUp(null);
      if (shown) {
        signOutLeftYes(shown.profile.email, shown.proof, (gone) => leftSays(gone ? LEFT_CODES : LEFT_CODES_IN));
      }
    }, { unfinished: true, left: mode === "codes" ? LEFT_CODES : LEFT_TEXT });
  }, [mode, setUp]);

  const check = useCallback(() => {
    const current = latest();
    setMode("checking");
    setupStatus()
      .then((s) => {
        if (s.needed) return { mode: "setup" };
        if (!hasUnfinishedSignIn()) return { mode: "signin" };
        // in the middle of a sign-in: its second step - or, when it is over
        // meanwhile, the password form saying why (a server that cannot say:
        // just the form)
        return signInState().then(
          (unfinished) => ({ mode: unfinished.next, step: unfinished }),
          (e) => ({ mode: "signin", why: e.code === "start_again" ? e.message : "" }));
      })
      .then((next) => {
        if (!current()) return;
        if (next.step) setStep(next.step);
        if (next.why) setNotice({ text: next.why, kind: "info" });
        setMode(next.mode);
      })
      .catch((e) => {
        if (!current()) return;
        setCheckErr(e.message);
        setMode("unchecked");
      });
  }, [latest]);
  // asked on arrival - not while a signed-out screen shows (its answer would replace it)
  const startHere = !arrival && !ended;
  useEffect(() => { if (startHere) check(); }, [startHere, check]);

  function show(next, address = email, note = "", kind = "ok") {
    setEmail(address);
    setNotice({ text: note, kind });
    setMode(next);
  }
  // "I have saved them": the console opens only on this account's own session
  async function codesSaved() {
    const { profile } = setUp;
    const whose = await whoseSessionNow(profile.email);
    if (whose === "mine") onSession(profile);
    else show("signin", profile.email, whose === "other" ? OTHER_ACCOUNT : SET_UP_ENDED, "info");
  }
  // the second step said this sign-in is over: the password comes first again
  const startAgain = (why) => show("signin", step.email, why, "info");
  const anotherAccount = () => show("signin", "");

  // distinct titles: each change takes the focus to the new heading (AuthCard)
  if (mode === "ended") {
    return <SignedOut reason={ended} onSignIn={check} onForgot={() => show("forgot")} />;
  }
  if (mode === "checking") {
    return (
      <AuthCard title="Checking the server">
        <div className="center-msg" role="status"><span className="spinner" />Loading...</div>
      </AuthCard>
    );
  }
  if (mode === "unchecked") {
    return (
      <AuthCard title="Could not check the server">
        <div className="banner banner-error flush" role="alert">
          Could not ask the server whether it needs setting up: {checkErr}
        </div>
        <button type="button" className="primary-btn" onClick={check}>Try again</button>
        <button type="button" className="link-btn" onClick={() => show("signin")}>Sign in</button>
      </AuthCard>
    );
  }
  if (mode === "setup") return <Setup onSignIn={(note) => show("signin", email, note)} />;
  if (mode === "forgot") {
    return <ForgotPassword initialEmail={email} onBack={(a) => show("signin", a)} />;
  }
  if (mode === "code") {
    return <CodeStep step={step} onSignedIn={onSession} onStartAgain={startAgain} onCancel={anotherAccount} />;
  }
  if (mode === "set_up") {
    // the cookie is this account's from here on: a request of another tab's account is refused by the server
    // (N1005) - this tab sends none with a session until its codes are saved, and keeps no address meanwhile (N1017)
    return (
      <SetUpTwoStep step={step} onStartAgain={startAgain} onCancel={anotherAccount}
                    onSetUp={(profile, codes) => {
                      setSetUp({ profile, codes, proof: sessionProof() });
                      setMode("codes");
                    }} />
    );
  }
  if (mode === "codes") {
    // signed in already (the session cookie is set) - the console opens once
    // the codes are saved: they are never shown again
    return (
      <AuthCard title="Save your recovery codes"
                sub="Two-step sign-in is set up. One more thing before the console opens:">
        <RecoveryCodes codes={setUp.codes} email={setUp.profile.email} onDone={codesSaved} />
      </AuthCard>
    );
  }
  return (
    <Login initialEmail={email} notice={notice.text} noticeKind={notice.kind}
           onStep={(next) => { setStep(next); setMode(next.next); }}
           onForgot={(a) => show("forgot", a)} />
  );
}
