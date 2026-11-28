import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import App from "../App.jsx";
import { ENDED_CODES } from "../api.js";
import { CODE, LOGIN, fakeServer, inMinutes, screenTold, signIn } from "../test/server.js";
import Entrance from "./Entrance.jsx";
import SignedOut from "./SignedOut.jsx";

// What a screen has to tell when it appears is told to a screen reader ONCE (the user's Gate 2 answer J2 - BD50-1's
// pattern found outside the password form; N905, N906). In a real browser a screen's first draw puts a region and
// its text into the page in ONE task, and screen readers do not announce such a region as a rule. Where the focus
// goes to the screen's heading (AuthCard): the heading is described by it, and it is no live region (BD50-1's way) -
// the signed-out screen, the department viewer's "No department yet", the setup's "Check your email". Where nothing
// has the focus (the console's first draw after a sign-in, or a page opened late): App's polite Announce puts a text
// it has at its first draw in only after the region has been in the page a moment - later changes as before. What is
// seen does not change. Only fetch and the stored profile are the console's outer world here.
const STATUS = { "GET /api/v1/setup/status": { body: { needed: false } } };
const PROFILE = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const dashboard = Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, { status: 500, body: { detail: "not in this test" } }]));

describe("a signed-out screen tells why with its focused heading (J2 (a), N905)", () => {
  test.each([...ENDED_CODES, "other_account"])("%s: the heading has the focus and is described by the whole reason, "
    + "shown in its banner and in no live region", async (code) => {
    render(<SignedOut reason={{ code, detail: "", where: null }} onSignIn={() => {}} onForgot={() => {}} />);
    const said = await screen.findByText((_, el) => el?.classList.contains("banner") && el.textContent !== "");
    const heading = await screenTold(said.textContent);
    expect(heading).toHaveFocus();
    expect(heading).toHaveAccessibleDescription(said.textContent);              // the whole of it
    expect(said).toHaveClass("banner", "banner-info", "flush");                // seen as before
  });

  test("the server's own sentence, and a newer sign-in's where and when: told the same way", async () => {
    render(<SignedOut reason={{ code: "idle", detail: "Signed out by the server's own words.", where: null }}
                      onSignIn={() => {}} onForgot={() => {}} />);
    expect(await screenTold("Signed out by the server's own words.")).toHaveFocus();
  });
});

describe("the cards whose heading takes the focus tell their sentence with it (J2, N905)", () => {
  test("a department viewer without a department: \"No department yet\" says why with its heading", async () => {
    signIn({ role: "dept_viewer", department_scope: null });
    fakeServer({ ...STATUS });
    render(<App />);
    const heading = await screenTold("This account has no department yet - ask your administrator to set one, then "
                                     + "sign in again.");
    expect(heading).toHaveTextContent("No department yet");
    expect(heading).toHaveFocus();
  });

  test("the setup's \"Check your email\" says where the link went with its heading", async () => {
    fakeServer({ "GET /api/v1/setup/status": { body: { needed: true } },
                 "POST /api/v1/setup": { status: 202, body: { status: "sent", sent_to: "o***@example.test",
                                                              expires_hours: 1, outbox: false } } });
    render(<Entrance onSession={vi.fn()} />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Setup code"), "SETUP-CODE-1234");
    await user.type(screen.getByLabelText("Super administrator's email"), "owner@example.test");
    await user.click(screen.getByRole("button", { name: "Send the setup link" }));
    const heading = await screenTold("We sent a link to o***@example.test.");
    expect(heading).toHaveTextContent("Check your email");
    expect(heading).toHaveFocus();
  });
});

// a polite region and when its text came: the region's first moment in the page, and each text it then took
function watchRegion(match) {
  const seen = { added: null, texts: [], filledAfter: null };
  const look = () => {
    const region = [...document.querySelectorAll("[aria-live='polite']")].find(match);
    if (!region) return;
    if (seen.added === null) seen.added = performance.now();
    const text = region.textContent;
    if (seen.texts[seen.texts.length - 1] !== text) {
      seen.texts.push(text);
      if (text && seen.filledAfter === null) seen.filledAfter = performance.now() - seen.added;
    }
  };
  const watch = new MutationObserver(look);
  watch.observe(document.body, { childList: true, characterData: true, subtree: true });
  return { seen, stop: () => watch.disconnect() };
}
const aMoment = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });

describe("what the console's first draw has to say is put into its region after the region (J2 (b), N906)", () => {
  // the sign-in screens: the password and a recovery code typed - well under 1 s alone
  test("signed in with a recovery code: the note is seen at once, and told once, after its region is in the page",
    async () => {
      const NOTE = "You signed in with a recovery code. You have 7 recovery codes left.";
      fakeServer({ ...STATUS, ...dashboard,
                   [LOGIN]: { body: { next: "code", expires_at: inMinutes(5), email: PROFILE.email } },
                   [CODE]: { body: { ...PROFILE, recovery_codes_left: 7 } } });
      render(<App />);
      const user = userEvent.setup();
      await user.type(await screen.findByLabelText("Email"), PROFILE.email);
      await user.type(screen.getByLabelText("Password"), "a long passphrase here");
      await user.click(screen.getByRole("button", { name: "Sign in" }));
      await user.click(await screen.findByRole("button", { name: "Use a recovery code" }));
      await user.type(screen.getByLabelText("Recovery code"), "ABCD-EFGH-JKLM-NPQR");
      const told = watchRegion((r) => r.closest(".banner") !== null);
      let seenFirst = null;                          // the seen copy's text when the told region first appears
      const sight = new MutationObserver(() => {
        if (seenFirst === null && told.seen.added !== null) {
          seenFirst = document.querySelector(".banner [aria-hidden='true']")?.textContent ?? "";
        }
      });
      sight.observe(document.body, { childList: true, characterData: true, subtree: true });
      await user.click(screen.getByRole("button", { name: "Sign in" }));
      await screen.findByRole("button", { name: "Overview" });
      await aMoment(300);
      told.stop();
      expect(told.seen.texts.filter(Boolean)).toEqual([NOTE]);                    // told once
      expect(told.seen.texts[0]).toBe("");                                        // the region came first, empty
      expect(told.seen.filledAfter).toBeGreaterThanOrEqual(50);                   // ... and its text a moment later
      sight.disconnect();
      expect(document.querySelector(".banner [aria-live='polite']")).toHaveClass("sr-only");    // seen once only
      expect(seenFirst).toBe(NOTE);                                               // seen at once, as before
      expect(screen.getByText(NOTE, { selector: "[aria-hidden='true']" }).closest(".banner")).toHaveClass("banner-info");
    });

  test("a page opened in the last quarter of an hour: when it ends is told once, after its region is in the page",
    async () => {
      const ends = inMinutes(10);
      signIn({ ...PROFILE, signed_in_until: ends });
      fakeServer({ ...dashboard, "GET /api/v1/auth/session": { body: { ...PROFILE, signed_in_until: ends,
        idle_until: inMinutes(30), now: new Date().toISOString() } } });          // the server agrees: 10 min left
      const told = watchRegion((r) => r.classList.contains("ends-soon"));
      render(<App />);
      await screen.findByRole("banner");
      await aMoment(300);
      told.stop();
      const said = told.seen.texts.filter(Boolean);
      expect(said).toHaveLength(1);
      expect(said[0]).toMatch(/^This sign-in ends at .+ - then you need to sign in again\.$/);
      expect(told.seen.texts[0]).toBe("");
      expect(told.seen.filledAfter).toBeGreaterThanOrEqual(50);
    });
});
