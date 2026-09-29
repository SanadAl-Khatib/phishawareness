import React, { useCallback, useEffect, useState } from "react";
import { setupStatus } from "../api.js";
import { useLatest } from "../hooks.js";
import AuthCard from "./AuthCard.jsx";
import ForgotPassword from "./ForgotPassword.jsx";
import Login from "./Login.jsx";
import Setup from "./Setup.jsx";

// Everything a signed-out visitor can reach. On arrival the server says
// whether it still needs first-run setup (or a recovery is open): then the
// setup screen, otherwise sign-in. When it cannot be asked (not up yet, rate
// limited) the visitor is told and chooses: ask again, or sign in - a new
// install must not end on a sign-in nobody can pass (review FX7).
// "Forgot password?" hangs off sign-in; the typed address travels between
// the screens. `arrival` ({email, notice}): an account link was just used -
// straight to sign-in with that address.
export default function Entrance({ onSession, arrival = null }) {
  const [mode, setMode] = useState(arrival ? "signin" : "checking");
  const [email, setEmail] = useState(arrival?.email || "");
  const [notice, setNotice] = useState(arrival?.notice || "");
  const [checkErr, setCheckErr] = useState("");
  const latest = useLatest();

  const check = useCallback(() => {
    const current = latest();
    setMode("checking");
    setupStatus()
      .then((s) => current() && setMode(s.needed ? "setup" : "signin"))
      .catch((e) => {
        if (!current()) return;
        setCheckErr(e.message);
        setMode("unchecked");
      });
  }, [latest]);
  useEffect(() => { if (!arrival) check(); }, [arrival, check]);

  function show(next, address = email, note = "") {
    setEmail(address);
    setNotice(note);
    setMode(next);
  }

  // distinct titles: each change takes the focus to the new heading (AuthCard)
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
  return (
    <Login onSession={onSession} initialEmail={email} notice={notice}
           onForgot={(a) => show("forgot", a)} />
  );
}
