import React from "react";
import { resetTwoStep } from "../api.js";
import CodeDialog from "./CodeDialog.jsx";

// An administrator resets someone's lost two-step sign-in (Phase 6b; Phase 6
// Gate 1 Q6): the person's authenticator and recovery codes go, their
// sign-ins end, and they set it up again at their next sign-in. The server
// wants a code of the ADMINISTRATOR's own authenticator with it (a step-up:
// a session alone - left open, or stolen - resets nobody). `user`: the
// account's row ({id, email}); `onDone()`: it was reset; `onCancel()`.
export default function ResetTwoStep({ tenantId, user, onDone, onCancel }) {
  return (
    <CodeDialog title={`Reset two-step sign-in for ${user.email}?`} submit="Reset two-step sign-in"
                busyWith="Resetting..." danger onCancel={onCancel}
                work={async (code) => {
                  await resetTwoStep(tenantId, user.id, code);
                  onDone();
                }}>
      <strong>{user.email}</strong> can no longer use their authenticator app or recovery codes, and is
      signed out everywhere. At their next sign-in they set two-step sign-in up again. They are told by
      email that you did this.
    </CodeDialog>
  );
}
