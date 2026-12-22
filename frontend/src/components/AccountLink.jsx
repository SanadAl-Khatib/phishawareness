import React, { useCallback, useEffect, useState } from "react";
import { completeLink, inspectLink } from "../api.js";
import { LEFT_LINK, holdSecret } from "../away.js";
import { useLatest, useTypedSecret } from "../hooks.js";
import { ended } from "../sentence.js";
import { localDateTime } from "../time.js";
import AuthCard from "./AuthCard.jsx";

// The page an emailed link opens (first-run setup, an invitation, a password
// reset): it shows whose account the link is for, then sets the password.
// The server checks the password against its policy and answers with every
// rule a refused one breaks.
const TITLES = {
  setup: "Finish setting up",
  invite: "Accept your invitation",
  reset: "Choose a new password",
};
const HINTS = [
  "At least 12 characters - a few unrelated words work well",
  "Not a common or leaked password",
  "Not your name, email address or organisation",
  "No runs like 1234 or abcd, no repeats like aaaa",
];
const MISMATCH = "The two passwords are not the same.";
const UNUSABLE = "This link is not valid any more - it may have expired or already been used. "
  + "Ask for a new one.";

function explain({ purpose, email, organisation }) {
  if (purpose === "setup") return `Choose the password of the super administrator, ${email}.`;
  if (purpose === "invite") {
    return `${email} is invited to ${ended(organisation || "PhishAwareness")} Choose a password to accept.`;
  }
  return `Choose a new password for ${email}.`;
}

export default function AccountLink({ token, onDone, onCancel }) {
  const [info, setInfo] = useState(null);           // {purpose, email, organisation, expires_at}
  const [dead, setDead] = useState(token ? "" : UNUSABLE);
  const [loadErr, setLoadErr] = useState("");
  const password = useTypedSecret();                // each in its field alone, never in the page's HTML (N3536)
  const repeat = useTypedSecret();
  const [typed, setTyped] = useState({ password: false, repeat: false });     // ... here only whether one is typed
  const [problems, setProblems] = useState([]);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const latest = useLatest();
  const latestSave = useLatest();       // a save answered after this page was replaced is ignored
  // the link's token and the passwords typed here: a page the browser gives back from its cache never shows them
  // again - covered for good, "Start again" (Phase 8, G1b - away.js); at the return the page leaves (App lets the
  // token go) and what was typed with it. The cover says the way on: the e-mail's link again (N2402)
  const cancel = React.useRef(onCancel);
  cancel.current = onCancel;
  useEffect(() => holdSecret(() => {
    password.empty();
    repeat.empty();
    cancel.current();
  }, { unfinished: true, left: LEFT_LINK }), [password, repeat]);

  const load = useCallback(() => {
    if (!token) return;
    setLoadErr("");
    const current = latest();
    inspectLink(token)
      .then((i) => current() && setInfo(i))
      .catch((e) => {
        if (!current()) return;
        if (e.status === 400) setDead(e.message);
        else setLoadErr(e.message);
      });
  }, [token, latest]);
  useEffect(() => { load(); }, [load]);

  async function submit(e) {
    e.preventDefault();
    if (busy) return;
    setProblems([]);
    const chosen = password.read();
    if (chosen !== repeat.read()) {
      setErr(MISMATCH);
      return;
    }
    setErr("");
    setBusy(true);
    const current = latestSave();
    try {
      const done = await completeLink(token, chosen);
      if (current()) await onDone(done.email);     // stays "Saving..." until App has moved on
    } catch (ex) {
      if (!current()) return;
      if (ex.status === 400) setDead(ex.message);
      else if (ex.problems?.length) setProblems(ex.problems);
      else setErr(ex.message);
    } finally {
      setBusy(false);
    }
  }

  if (dead) {
    return (
      <AuthCard title="This link cannot be used">
        <div className="banner banner-error flush" role="alert">{dead}</div>
        <button type="button" className="primary-btn" onClick={onCancel}>Go to sign in</button>
      </AuthCard>
    );
  }
  if (!info) {
    return (
      <AuthCard title={loadErr ? "Could not check your link" : "Checking your link"}>
        {loadErr ? (
          <>
            <div className="banner banner-error flush" role="alert">{loadErr}</div>
            <button type="button" className="primary-btn" onClick={load}>Try again</button>
          </>
        ) : (
          <div className="center-msg" role="status"><span className="spinner" />Checking...</div>
        )}
      </AuthCard>
    );
  }

  const refused = problems.length > 0;
  function edited(which, e) {
    const some = e.target.value !== "";
    setTyped((now) => ({ ...now, [which]: some }));
    setErr("");
  }
  return (
    <AuthCard title={TITLES[info.purpose] || TITLES.reset} sub={explain(info)}>
      <form onSubmit={submit}>
        <div className="field">
          <label htmlFor="link-email">Email</label>
          <input id="link-email" className="input" type="email" value={info.email}
                 autoComplete="username" readOnly />
        </div>
        <ul className="hints" id="link-hints">
          {HINTS.map((h) => <li key={h}>{h}</li>)}
        </ul>
        <div className="field">
          <label htmlFor="link-password">New password</label>
          <input
            id="link-password"
            required
            className="input"
            type="password"
            ref={password.ref}
            onChange={(e) => edited("password", e)}
            autoComplete="new-password"
            aria-describedby="link-hints link-problems"
            aria-invalid={refused}
          />
        </div>
        <div className="field">
          <label htmlFor="link-repeat">Repeat the password</label>
          <input
            id="link-repeat"
            required
            className="input"
            type="password"
            ref={repeat.ref}
            onChange={(e) => edited("repeat", e)}
            aria-describedby="link-problems"
            aria-invalid={err === MISMATCH}
            autoComplete="new-password"
          />
        </div>
        <button className="primary-btn" disabled={!typed.password || !typed.repeat} aria-disabled={busy || undefined}>
          {busy ? <><span className="spinner" />Saving...</> : "Set password"}
        </button>
        <div className="err" role="alert" id="link-problems">
          {err}
          {refused && (
            <>
              This password cannot be used:
              <ul>{problems.map((p) => <li key={p}>{p}</li>)}</ul>
            </>
          )}
        </div>
      </form>
      {/* not while saving: the link may already be used and its account moving on */}
      <button type="button" className="link-btn" aria-disabled={busy || undefined}
              onClick={() => { if (!busy) onCancel(); }}>Cancel</button>
      {/* as every other date and time of the console - a 24-hour time (N1138); an end it cannot read is not written */}
      {localDateTime(info.expires_at) && (
        <div className="note">This link works until {localDateTime(info.expires_at)}.</div>
      )}
    </AuthCard>
  );
}
