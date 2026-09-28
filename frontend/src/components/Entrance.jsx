import React, { useState } from "react";
import ForgotPassword from "./ForgotPassword.jsx";
import Login from "./Login.jsx";

// Everything a signed-out visitor can reach: sign-in and "Forgot password?".
// The typed address travels between the two screens.
export default function Entrance({ onSession }) {
  const [mode, setMode] = useState("signin");
  const [email, setEmail] = useState("");

  function show(next, address) {
    setEmail(address);
    setMode(next);
  }

  if (mode === "forgot") {
    return <ForgotPassword initialEmail={email} onBack={(a) => show("signin", a)} />;
  }
  return <Login onSession={onSession} initialEmail={email} onForgot={(a) => show("forgot", a)} />;
}
