import React from "react";

// What came of the last change of a run, said beside the button that made it (`at`: its place on the page) - a refusal
// in the server's own sentence, or what was done. Both regions are there from the start (RA15).
export const NOTHING = { at: "", err: "", ok: "" };

export default function Said({ note, at }) {
  const { err, ok } = note.at === at ? note : NOTHING;
  return (
    <>
      <div role="alert" className={err ? "banner banner-error flush" : undefined}>{err}</div>
      <div role="status" className={ok ? "banner banner-ok flush" : undefined}>{ok}</div>
    </>
  );
}
