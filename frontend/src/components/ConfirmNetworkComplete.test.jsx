import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import App from "../App.jsx";
import { deferred, fakeServer, signIn } from "../test/server.js";
import ConfirmNetwork from "./ConfirmNetwork.jsx";

// The code to go on sends only a COMPLETE code (the user's Gate 2 answer A1; N643, N644, N652): what the servers'
// own check reads as the authenticator's code - at most 64 characters that, with every white-space character dropped
// (exactly Python's 29), are six decimal digits of any script. A server that cannot read a code counts it as a WRONG
// one: one of the 5 tries from that network, and on the account's lock. Anything else that is not empty: nothing is
// sent, the entry stays, the focus stays in (or comes back to) the field, which is marked, and its line says what to
// type - the mark and the line go at the next send. An empty field (or only white space) is as before; a complete
// code is sent as before - the field's value as typed.
const SUMMARY = "GET /api/v1/tenants/t1/dashboard/summary";
const CONFIRM = "POST /api/v1/auth/session/confirm";
const PAUSED_SAID = "This sign-in is being used from a network it has not used before. Type the code from your "
  + "authenticator app to go on.";
const WRONG_SAID = "That code is not right. Type the code your authenticator app shows now.";
const INCOMPLETE = "Type the 6 digits your authenticator app shows now.";
const SCORES = { scored: 7, campaigns: 2, mean_hrs: 41, max_hrs: 80, mean_susceptibility: 0.3,
                 employees_with_breached_submission: 1, band_distribution: {}, scope: null };
const OK = { body: { status: "ok" } };
const SPACES = [0x09, 0x0a, 0x0b, 0x0c, 0x0d, 0x1c, 0x1d, 0x1e, 0x1f, 0x20, 0x85, 0xa0, 0x1680,
                0x2000, 0x2001, 0x2002, 0x2003, 0x2004, 0x2005, 0x2006, 0x2007, 0x2008, 0x2009, 0x200a,
                0x2028, 0x2029, 0x202f, 0x205f, 0x3000];
const hex = (cp) => `U+${cp.toString(16).toUpperCase().padStart(4, "0")}`;
const between = (cp) => `123${String.fromCodePoint(cp)}456`;
const six = (first) => Array.from({ length: 6 }, (_, i) => String.fromCodePoint(first + i)).join("");

// The overview's first question is paused; asked again, it answers.
function pausedConsole(confirm) {
  signIn({ email: "ana@example.test" });
  return fakeServer({
    [SUMMARY]: [{ status: 401, body: { detail: PAUSED_SAID, code: "confirm_again" } }, { body: SCORES }],
    "GET /api/v1/tenants/t1/dashboard/departments": { body: [] },
    "GET /api/v1/tenants/t1/dashboard/campaigns": { body: [] },
    "GET /api/v1/tenants/t1/dashboard/trend": { body: [] },
    [CONFIRM]: confirm,
  });
}
// The question alone, as App draws it.
function alone() {
  signIn({ email: "ana@example.test" });
  const server = fakeServer({ [CONFIRM]: OK });
  const confirmed = vi.fn();
  render(<div className="shell"><ConfirmNetwork sentence={PAUSED_SAID} onConfirmed={confirmed} onSignOut={() => {}} /></div>);
  return { server, confirmed, user: userEvent.setup(), box: screen.getByRole("dialog") };
}
const asked = () => screen.findByRole("dialog", { name: "Type your code to go on" });
const field = () => screen.getByLabelText("Code from your authenticator app");
const goOn = (box) => within(box).getByRole("button", { name: "Go on" });
const lineOf = (box) => within(box).getByRole("alert");
const aMoment = () => new Promise((resolve) => { setTimeout(resolve, 150); });

describe("not a complete code: nothing is sent (A1, N644)", () => {
  test("five digits and Go on: no try is counted - the entry stays, the field is marked and has the focus, and "
       + "its line says what to type", async () => {
    const user = userEvent.setup();
    const server = pausedConsole(OK);
    render(<App />);
    const box = await asked();
    await user.type(field(), "12345");
    await user.click(goOn(box));
    await waitFor(() => expect(lineOf(box)).toHaveTextContent(INCOMPLETE));
    expect(lineOf(box).textContent).toBe(INCOMPLETE);
    expect(lineOf(box)).toHaveClass("banner", "banner-error");      // shown as the question's refusals are
    expect(field()).toHaveValue("12345");
    expect(field()).toHaveFocus();
    expect(field()).toHaveAttribute("aria-invalid", "true");
    expect(field()).toHaveAccessibleDescription(expect.stringContaining(INCOMPLETE));
    await aMoment();
    expect(server.sent(CONFIRM)).toHaveLength(0);
    expect(server.sent(SUMMARY)).toHaveLength(1);                  // the paused request still waits
    expect(screen.queryByText("Employees scored")).toBeNull();
    expect(screen.getByRole("dialog", { name: "Type your code to go on" })).toBe(box);
  });

  test("seven digits and Enter in the field: the same - the focus stays in the field", async () => {
    const user = userEvent.setup();
    const server = pausedConsole(OK);
    render(<App />);
    const box = await asked();
    await user.type(field(), "1234567{Enter}");
    await waitFor(() => expect(lineOf(box)).toHaveTextContent(INCOMPLETE));
    expect(field()).toHaveValue("1234567");
    expect(field()).toHaveFocus();
    expect(field()).toHaveAttribute("aria-invalid", "true");
    await aMoment();
    expect(server.sent(CONFIRM)).toHaveLength(0);
  });

  test("the mark and the line go at the next send; a complete code then goes on as before", async () => {
    const held = deferred();
    const user = userEvent.setup();
    const server = pausedConsole(() => held.promise);
    render(<App />);
    const box = await asked();
    await user.type(field(), "12345");
    await user.click(goOn(box));
    await waitFor(() => expect(lineOf(box)).toHaveTextContent(INCOMPLETE));
    await user.type(field(), "6");
    expect(field()).toHaveAttribute("aria-invalid", "true");       // not at a key: at the send
    await user.click(goOn(box));
    await waitFor(() => expect(server.sent(CONFIRM)).toHaveLength(1));
    expect(lineOf(box)).toBeEmptyDOMElement();
    expect(lineOf(box)).not.toHaveClass("banner-error");
    expect(field()).not.toHaveAttribute("aria-invalid");
    await aMoment();
    expect(lineOf(box)).toBeEmptyDOMElement();                     // and it does not come back
    held.resolve(OK);
    expect(await screen.findByText("Employees scored")).toBeInTheDocument();
    expect(server.sent(CONFIRM).map((r) => r.json())).toEqual([{ code: "123456" }]);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  test("a wrong code after it is said as before - the field emptied and focused, not marked", async () => {
    const user = userEvent.setup();
    const server = pausedConsole([{ status: 403, body: { detail: WRONG_SAID, code: "wrong_code" } }, OK]);
    render(<App />);
    const box = await asked();
    await user.type(field(), "0000");
    await user.click(goOn(box));
    await waitFor(() => expect(lineOf(box)).toHaveTextContent(INCOMPLETE));
    await user.type(field(), "00");
    await user.click(goOn(box));
    await waitFor(() => expect(lineOf(box)).toHaveTextContent(WRONG_SAID));
    expect(lineOf(box).textContent).toBe(WRONG_SAID);
    expect(field()).toHaveValue("");
    expect(field()).toHaveFocus();
    expect(field()).not.toHaveAttribute("aria-invalid");
    await aMoment();
    expect(lineOf(box).textContent).toBe(WRONG_SAID);
    expect(server.sent(CONFIRM).map((r) => r.json())).toEqual([{ code: "000000" }]);
  });

  test("sent again while not complete, the line is said again: its region is emptied first, then says it",
    async () => {
      const user = userEvent.setup();
      const server = pausedConsole(OK);
      render(<App />);
      const box = await asked();
      await user.type(field(), "12345");
      await user.click(goOn(box));
      await waitFor(() => expect(lineOf(box)).toHaveTextContent(INCOMPLETE));
      const region = lineOf(box);
      const texts = [];
      const watch = new MutationObserver(() => texts.push(region.textContent));
      watch.observe(region, { childList: true, characterData: true, subtree: true });
      await user.click(goOn(box));
      await waitFor(() => expect(texts).toEqual(["", INCOMPLETE]));
      watch.disconnect();
      expect(field()).toHaveFocus();
      expect(field()).toHaveValue("12345");
      expect(server.sent(CONFIRM)).toHaveLength(0);
    });

  test("only white space, or nothing at all: as before - Go on cannot be pressed, and Enter sends and says nothing",
    async () => {
      const user = userEvent.setup();
      const server = pausedConsole(OK);
      render(<App />);
      const box = await asked();
      await user.type(field(), "   ");
      expect(goOn(box)).toBeDisabled();
      await user.keyboard("{Enter}");
      await user.clear(field());
      expect(goOn(box)).toBeDisabled();
      await user.keyboard("{Enter}");
      await aMoment();
      expect(lineOf(box)).toBeEmptyDOMElement();
      expect(field()).not.toHaveAttribute("aria-invalid");
      expect(server.sent(CONFIRM)).toHaveLength(0);
    });
});

describe("what is complete, sent as the field holds it (A1, N652)", () => {
  // a text field holds no line break: the browser drops U+000A and U+000D as they come in - nothing is left for the
  // check to drop, and the six digits are sent as the field holds them
  test.each(SPACES.map((cp) => [hex(cp), cp]))("%s between the digits is white space: complete, and sent",
    async (_, cp) => {
      const { server, confirmed, user, box } = alone();
      await user.click(field());
      await user.paste(between(cp));
      const shown = field().value;
      expect(shown).toBe(cp === 0x0a || cp === 0x0d ? "123456" : between(cp));
      await user.click(goOn(box));
      await waitFor(() => expect(confirmed).toHaveBeenCalledTimes(1));
      expect(server.sent(CONFIRM).map((r) => r.json())).toEqual([{ code: shown }]);
      expect(lineOf(box)).toBeEmptyDOMElement();
    });

  test.each([["U+FEFF", 0xfeff], ["U+200B", 0x200b], ["U+180E", 0x180e]])(
    "%s between the digits is no white space to the server: not sent, and the line says what to type",
    async (_, cp) => {
      const { server, confirmed, user, box } = alone();
      await user.click(field());
      await user.paste(between(cp));
      expect(field()).toHaveValue(between(cp));
      await user.click(goOn(box));
      await waitFor(() => expect(lineOf(box)).toHaveTextContent(INCOMPLETE));
      expect(field()).toHaveAttribute("aria-invalid", "true");
      expect(field()).toHaveFocus();
      expect(confirmed).not.toHaveBeenCalled();
      expect(server.sent(CONFIRM)).toHaveLength(0);
    });

  test("six Arabic-Indic digits are a complete code: sent as typed", async () => {
    const { server, confirmed, user, box } = alone();
    await user.click(field());
    await user.paste(six(0x660));
    await user.click(goOn(box));
    await waitFor(() => expect(confirmed).toHaveBeenCalledTimes(1));
    expect(server.sent(CONFIRM).map((r) => r.json())).toEqual([{ code: six(0x660) }]);
  });

  test.each([["five digits", "12345"], ["seven digits", "1234567"]])("%s: not sent, and the line is said",
    async (_, typed) => {
      const { server, confirmed, user, box } = alone();
      await user.type(field(), typed);
      await user.click(goOn(box));
      await waitFor(() => expect(lineOf(box)).toHaveTextContent(INCOMPLETE));
      await aMoment();
      expect(confirmed).not.toHaveBeenCalled();
      expect(server.sent(CONFIRM)).toHaveLength(0);
    });
});
