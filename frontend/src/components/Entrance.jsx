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
// typed address travels between the screens.
export default function Entrance({ onSession }) {
  const [mode, setMode] = useState("checking");
  const [email, setEmail] = useState("");
  const [notice, setNotice] = useState("");
  const latest = useLatest();

  useEffect(() => {
    const current = latest();
    setupStatus()
      .then((s) => current() && setMode(s.needed ? "setup" : "signin"))
      .catch(() => current() && setMode("signin"));     // sign-in says what is wrong
  }, [latest]);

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
