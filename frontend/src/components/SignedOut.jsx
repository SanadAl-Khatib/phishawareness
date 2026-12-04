import React from "react";
import { localDateTime } from "../time.js";
import AuthCard from "./AuthCard.jsx";

// The screen after the server ended a session (Phase 6a-1): why - in the
// server's words where it gave them - and sign-in one action away.
// `reason`: api.js endedReason {code, detail, where}.
// Where Security is (Gate 2, G2-F 1) - the backend's words (mail/templates.py WHERE_SECURITY); since S14 (N1507)
// as the layout is: Account in the side menu, behind Menu on a phone.
const WHERE_SECURITY = "In the console, open Account in the side menu (on a phone: Menu, then Account). Security "
  + "is on that page.";
const SCREENS = {
  signed_out: ["You are signed out", "You are signed out. Sign in to continue."],
  idle: ["Signed out after inactivity", "You were signed out after a while without activity. Sign in again."],
  expired: ["Your sign-in has ended", "You were signed out because a sign-in lasts a limited time. Sign in again."],
  signed_in_elsewhere: ["Signed in somewhere else", ""],
  password_changed: ["Your password was changed",
                     "You were signed out because this account's password was changed."],
  access_changed: ["Your access was changed", "You were signed out because this account's access was changed."],
  removed: ["Account disabled or removed", "You were signed out because this account was disabled or removed."],
  // Phase 7a (N18, N19)
  different_browser: ["Used from another browser",
                      "You were signed out because this sign-in was used from another browser. If that wasn't "
                      + "you, sign in again and go to Security. " + WHERE_SECURITY],
  reported: ["You said a sign-in wasn't you",
             "You were signed out because this account's owner said a sign-in wasn't them. Check your email "
             + "for the link to choose a new password."],
  ended_by_owner: ["Sign-in ended",
                   "You were signed out because this sign-in was ended from the account's Security page."],
  network_code_failed: ["Too many wrong codes",
                        "You were signed out because wrong codes were typed for this sign-in from a network it "
                        + "had not used. If that wasn't you, sign in again and go to Security. " + WHERE_SECURITY],
  // the console's own (sessionWatch.js): another tab signed this browser in as someone else
  other_account: ["Signed in to another account",
                  "This browser signed in to another account (in another tab or window), so this page "
                  + "stopped showing yours. Sign in again to continue here."],
};

// The newer sign-in, as far as the server knows it: when (local time), from
// which browser family and which network - nothing made up.
function elsewhere(where) {
  if (!where) return "This account signed in somewhere else, so it was signed out here.";
  const at = localDateTime(where.at);
  const network = where.network ? ` (network ${where.network})` : "";
  return `This account signed in again${at ? ` at ${at}` : ""} from ${where.browser || "another browser"}`
         + `${network}, so it was signed out here.`;
}

export default function SignedOut({ reason, onSignIn, onForgot }) {
  const code = SCREENS[reason.code] ? reason.code : "signed_out";
  const [title, said] = SCREENS[code];
  const other = code === "signed_in_elsewhere";
  const text = other ? `${elsewhere(reason.where)} If that wasn't you, reset your password.`
                     : reason.detail || said;
  // why: said with the heading, where the focus goes (AuthCard), which it describes - once. No live region: one put
  // in with its text is not announced as a rule, and one that were would say it a second time (BD50-1's way - the
  // user's Gate 2 answer J2, N905)
  return (
    <AuthCard title={title} describedBy="signed-out-text">
      <div id="signed-out-text" className="banner banner-info flush">{text}</div>
      <button type="button" className="primary-btn" onClick={onSignIn}>Sign in again</button>
      {other && (
        <button type="button" className="link-btn" onClick={onForgot}>Reset your password</button>
      )}
      {/* "This wasn't me" whose link could not be sent (FX27): another link is one press away */}
      {!other && reason.forgot === true && (
        <button type="button" className="link-btn" onClick={onForgot}>Forgot password?</button>
      )}
    </AuthCard>
  );
}
