import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { CODE, LOGIN, fakeServer, inMinutes, noticeTold, typeCode } from "../test/server.js";
import Entrance from "./Entrance.jsx";
import Login from "./Login.jsx";

// The password form's notice is told to a screen reader ONCE (the browser look's BD50-1; N904): in a real browser
// the notice used to be a status region put into the page and filled in the same task - which screen readers do
// not announce as a rule - while the focus went to the "Sign in" heading, which said nothing of it. Now the heading
// - where the focus goes as the form appears, as before - is described by the notice's whole text, and the notice
// is in no live region (it would be a second telling). What is seen does not change: the notice in its banner, at
// once. Only fetch is replaced (src/test/server.js).
const NEEDS_SAID = "This sign-in is from outside the countries your organisation trusts. An administrator must "
  + "approve it. Your administrators have been told - sign in again once they have approved it.";
const USED_UP = "The recovery code you typed is used up and will not work again.";
const STATUS = { "GET /api/v1/setup/status": { body: { needed: false } } };
const CANCEL = "POST /api/v1/auth/login/cancel";

// every notice the password form can show, with its kind (Entrance's `notice`: App's arrivals, the setup's note,
// the codes screen's, a reload's and a second step's "start again")
const NOTICES = [
  ["a sign-in Block stopped", NEEDS_SAID, "info"],
  ["... with a recovery code (C1)", `${NEEDS_SAID} ${USED_UP}`, "info"],
  ["a sign-in that has to start again (the server's start_again)",
   "Too many wrong codes - sign in again with your password.", "info"],
  ["another sign-in replaced it in this browser (not_this_sign_in)",
   "Another sign-in was started in this browser, so this one cannot go on - sign in again with your password.",
   "info"],
  ["a sign-in that ended meanwhile, after a reload", "This sign-in has ended - sign in again with your password.",
   "info"],
  ["the codes screen: another account signed in meanwhile",
   "Another account was signed in in this browser meanwhile, so this one cannot open here. Two-step sign-in is set "
   + "up - sign in again with your password and a code.", "info"],
  ["the codes screen: the sign-in ended meanwhile",
   "Two-step sign-in is set up, but this sign-in has ended - sign in again with your password and a code.", "info"],
  ["an account link was used", "Your password is set - sign in with it.", "ok"],
  ["a sign-out the server did not confirm",
   "You are signed out here, but the server did not confirm it - the sign-in ends by itself after 30 minutes "
   + "without use.", "ok"],
  ["the first-run setup was finished meanwhile", "Setup is already complete - sign in.", "ok"],
];

describe("the password form's notice is told with the focused heading - once (BD50-1, N904)", () => {
  test.each(NOTICES)("%s: the heading has the focus and is described by the notice's whole text; the notice is "
                     + "shown in its banner, and in no live region", async (_, text, kind) => {
    render(<Login notice={text} noticeKind={kind} onStep={() => {}} onForgot={() => {}} />);
    const heading = await noticeTold(text);
    expect(heading).toHaveFocus();
    const notice = screen.getByText(text);
    expect(notice).toHaveClass("banner", `banner-${kind}`, "flush");                // seen as before
    expect(document.getElementById(heading.getAttribute("aria-describedby"))).toBe(notice);
  });

  test("without a notice: the heading is described by nothing, and no notice is shown", async () => {
    render(<Login onStep={() => {}} onForgot={() => {}} />);
    const heading = screen.getByRole("heading", { name: "Sign in" });
    expect(heading).toHaveFocus();
    expect(heading).not.toHaveAttribute("aria-describedby");
    expect(heading).toHaveAccessibleDescription("");
    expect(document.querySelector(".banner")).toBeNull();
  });

  // the sign-in screens: three sign-ins typed through to their second step - well under 1 s alone (FX120b's rule)
  test("a stopped sign-in is told; a second one is told again on the new form; a form without a notice tells none",
    async () => {
      const said = vi.spyOn(console, "error");
      fakeServer({
        ...STATUS,
        [LOGIN]: { body: { next: "code", expires_at: inMinutes(5), email: "op@example.test" } },
        [CODE]: [{ status: 403, body: { detail: NEEDS_SAID, code: "needs_approval", recovery_used: true } },
                 { status: 403, body: { detail: NEEDS_SAID, code: "needs_approval" } }],
        [CANCEL]: { body: { status: "cancelled" } },
      });
      render(<Entrance onSession={vi.fn()} />);
      const user = userEvent.setup();
      const toTheCode = async () => {
        await user.type(screen.getByLabelText("Password"), "a long passphrase here");
        await user.click(screen.getByRole("button", { name: "Sign in" }));
        await screen.findByRole("heading", { name: "Enter your code" });
      };
      await user.type(await screen.findByLabelText("Email"), "op@example.test");
      await toTheCode();
      await user.click(screen.getByRole("button", { name: "Use a recovery code" }));
      await user.type(screen.getByLabelText("Recovery code"), "ABCD-EFGH-JKLM-NPQR");
      await user.click(screen.getByRole("button", { name: "Sign in" }));
      const first = await noticeTold(`${NEEDS_SAID} ${USED_UP}`);
      expect(first).toHaveFocus();

      await toTheCode();                                            // the second stop - the authenticator's code
      await typeCode(user, "123456");
      const second = await noticeTold(NEEDS_SAID);
      expect(second).not.toBe(first);                               // a new form: its heading takes the focus anew
      expect(second).toHaveFocus();
      expect(screen.queryByText(new RegExp(USED_UP))).toBeNull();

      await toTheCode();                                            // then the form without a notice
      await user.click(screen.getByRole("button", { name: "Use another account" }));
      const plain = await screen.findByRole("heading", { name: "Sign in" });
      expect(plain).toHaveFocus();
      expect(plain).toHaveAccessibleDescription("");
      expect(screen.queryByText(NEEDS_SAID)).toBeNull();
      expect(said).not.toHaveBeenCalled();
    });
});
