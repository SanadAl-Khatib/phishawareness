import React, { useEffect, useState } from "react";
import { setupStatus } from "../api.js";
import { useLatest } from "../hooks.js";
import AuthCard from "./AuthCard.jsx";
import ForgotPassword from "./ForgotPassword.jsx";
import Login from "./Login.jsx";
import Setup from "./Setup.jsx";

// Everything a signed-out visitor can reach. On arrival the server says
// whether it still needs first-run setup (or a recovery is open): then the
// setup screen, otherwise sign-in. "Forgot password?" hangs off sign-in; the
// typed address travels between the screens. `arrival` ({email, notice}):
// an account link was just used - straight to sign-in with that address.
export default function Entrance({ onSession, arrival = null }) {
  const [mode, setMode] = useState(arrival ? "signin" : "checking");
  const [email, setEmail] = useState(arrival?.email || "");
  const [notice, setNotice] = useState(arrival?.notice || "");
  const latest = useLatest();

  useEffect(() => {
    if (arrival) return;
    const current = latest();
    setupStatus()
      .then((s) => current() && setMode(s.needed ? "setup" : "signin"))
      .catch(() => current() && setMode("signin"));     // sign-in says what is wrong
  }, [arrival, latest]);

  function show(next, address = email, note = "") {
    setEmail(address);
    setNotice(note);
    setMode(next);
  }

  if (mode === "checking") {
    return (
      <AuthCard title="Phishing Risk Console">
        <div className="center-msg" role="status"><span className="spinner" />Loading...</div>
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
