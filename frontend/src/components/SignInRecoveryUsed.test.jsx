import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { CODE, LOGIN, fakeServer, inMinutes, noticeTold } from "../test/server.js";
import Entrance from "./Entrance.jsx";

// C1 (the user's Gate 2 answer; N645): Block stopped a sign-in after the right password and code - the server's 403
// `needs_approval` has ended it, and the password form says the server's sentence. A recovery code typed there is
// used up: the answer then carries `recovery_used: true` at the top of its body, and the form says, after the
// server's sentence and ONE space, in the same notice and told with it: "The recovery code you typed is used up
// and will not work again." Only the boolean true says it; the server decides, not which field was used. The notice
// is told with the focused "Sign in" heading, which it describes (BD50-1, N904 - test/server.js noticeTold). Only
// fetch is replaced (src/test/server.js).
const STATUS = "GET /api/v1/setup/status";
const NEEDS_SAID = "This sign-in is from outside the countries your organisation trusts. An administrator must "
  + "approve it. Your administrators have been told - sign in again once they have approved it.";
const USED_UP = "The recovery code you typed is used up and will not work again.";
const RECOVERY = "ABCD-EFGH-JKLM-NPQR";
const refusal = (more = {}) => ({ status: 403, body: { detail: NEEDS_SAID, code: "needs_approval", ...more } });

async function atTheCodeStep(answer) {
  const server = fakeServer({ [STATUS]: { body: { needed: false } },
                              [LOGIN]: { body: { next: "code", expires_at: inMinutes(5), email: "op@example.test" } },
                              [CODE]: answer });
  const onSession = vi.fn();
  const user = userEvent.setup();
  render(<Entrance onSession={onSession} />);
  await user.type(await screen.findByLabelText("Email"), "op@example.test");
  await user.type(screen.getByLabelText("Password"), "a long passphrase here");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  await screen.findByRole("heading", { name: "Enter your code" });
  return { server, onSession, user };
}
async function send(user, { recoveryField, code }) {
  if (recoveryField) await user.click(screen.getByRole("button", { name: "Use a recovery code" }));
  await user.type(screen.getByLabelText(recoveryField ? "Recovery code" : "Code from your authenticator app"), code);
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
}
// the password form's notice that says why the sign-in has to start again: what its heading is described by
const why = () => document.getElementById(screen.getByRole("heading", { name: "Sign in" })
  .getAttribute("aria-describedby"));

describe("a sign-in Block stopped with a recovery code says the code is used up (C1, N645)", () => {
  test("the recovery code: the server's sentence, one space, then that the code is used up - in its notice",
    async () => {
      const { server, onSession, user } = await atTheCodeStep(refusal({ recovery_used: true }));
      await send(user, { recoveryField: true, code: RECOVERY });
      await noticeTold(`${NEEDS_SAID} ${USED_UP}`);
      expect(why().textContent).toBe(`${NEEDS_SAID} ${USED_UP}`);
      expect(why()).toHaveClass("banner", "banner-info");
      expect(screen.getByLabelText("Email")).toHaveValue("op@example.test");     // nothing else on it changes
      expect(screen.getByLabelText("Password")).toHaveValue("");
      expect(screen.getByRole("alert")).toBeEmptyDOMElement();
      expect(server.sent(CODE).map((r) => r.json())).toEqual([{ code: RECOVERY }]);
      expect(onSession).not.toHaveBeenCalled();
    });

  test("told with it: the notice holds the whole of it at once, and the heading is described by it", async () => {
    const { user } = await atTheCodeStep(refusal({ recovery_used: true }));
    const texts = [];
    const watch = new MutationObserver(() => {
      const notice = document.getElementById("signin-notice");
      if (notice?.textContent) texts.push(notice.textContent);
    });
    watch.observe(document.body, { childList: true, characterData: true, subtree: true });
    await send(user, { recoveryField: true, code: RECOVERY });
    await noticeTold(`${NEEDS_SAID} ${USED_UP}`);
    watch.disconnect();
    expect([...new Set(texts)]).toEqual([`${NEEDS_SAID} ${USED_UP}`]);
  });

  test("the authenticator's code (the key absent): the server's sentence alone, as before", async () => {
    const { user } = await atTheCodeStep(refusal());
    await send(user, { recoveryField: false, code: "123456" });
    await noticeTold(NEEDS_SAID);
    expect(why().textContent).toBe(NEEDS_SAID);
  });

  test.each([["false", false], ["null", null], ["the text \"true\"", "true"], ["1", 1], ["an object", {}]])(
    "recovery_used %s: the server's sentence alone - only the boolean true says it", async (_, value) => {
      const { user } = await atTheCodeStep(refusal({ recovery_used: value }));
      await send(user, { recoveryField: true, code: RECOVERY });
      await noticeTold(NEEDS_SAID);
      expect(why().textContent).toBe(NEEDS_SAID);
    });

  test("the server decides, not the field: a recovery code typed where the app's code goes is said", async () => {
    const { user } = await atTheCodeStep(refusal({ recovery_used: true }));
    await send(user, { recoveryField: false, code: RECOVERY });
    await noticeTold(`${NEEDS_SAID} ${USED_UP}`);
    expect(why().textContent).toBe(`${NEEDS_SAID} ${USED_UP}`);
  });

  test("... and the recovery field answered without the key says nothing of a recovery code", async () => {
    const { user } = await atTheCodeStep(refusal());
    await send(user, { recoveryField: true, code: "123456" });
    await noticeTold(NEEDS_SAID);
    expect(why().textContent).toBe(NEEDS_SAID);
  });

  test("only Block's refusal says it: a sign-in that has to start again for another reason says its own sentence",
    async () => {
      const START_AGAIN = "This sign-in took too long - sign in again with your password.";
      const { user } = await atTheCodeStep({ status: 403, body: { detail: START_AGAIN, code: "start_again",
                                                                  recovery_used: true } });
      await send(user, { recoveryField: true, code: RECOVERY });
      await noticeTold(START_AGAIN);
      expect(screen.queryByText(new RegExp(USED_UP))).toBeNull();
    });
});
