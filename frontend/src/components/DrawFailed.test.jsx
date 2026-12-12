import React, { useState } from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { describe, expect, onTestFinished, test, vi } from "vitest";
import App from "../App.jsx";
import { deferred, fakeServer, signIn } from "../test/server.js";
import DrawFailed from "./DrawFailed.jsx";

// One safety net around the whole console (the user's Gate 2 answer E2; N649): an error while a page is drawn shows
// a card - a heading, one sentence, "Reload" - never a blank page; heard once (the focus on its heading, which the
// sentence describes); in the signed-out cards' layout (320 px). The error goes to the browser's console - what
// failed and where, never what the page held. Tests: a child that throws while drawing, at its first draw and at a
// later one; the card's Reload reloads the page (jsdom cannot navigate: it reports the reload as "not implemented");
// and the whole console. Only fetch and storage are the console's outer world here - and, in the whole console's
// case, the browser's own date formatting (O4b).
const TITLE = "This page could not be shown";
const SAID = "The console hit an error while drawing it. Reload to go on - anything typed and not yet saved has to be "
  + "typed again.";
const SECRET = "ABCD-EFGH-JKLM-NPQR";

// React and jsdom report a caught error on the console too: kept off the test output, and read. (React's
// development build throws it once more inside a stand-in event, for the debugger; jsdom would print that as
// "uncaught" - the page's error event, marked handled here, as a browser's console would still show it.)
function consoleErrors() {
  const handled = (e) => e.preventDefault();
  window.addEventListener("error", handled);
  onTestFinished(() => window.removeEventListener("error", handled));
  const said = vi.spyOn(console, "error").mockImplementation(() => {});
  return () => said.mock.calls.map((call) => call.map((a) => (a instanceof Error ? `${a.name}: ${a.message}\n${a.stack}`
    : String(a))).join(" "));
}
function Throws({ code }) {
  throw new Error(`cannot draw the codes list (${code.length} codes)`);
}
function BreaksLater() {
  const [broken, setBroken] = useState(false);
  if (broken) throw new TypeError("Cannot read properties of null (reading 'id')");
  return (
    <div>
      <p>Your recovery code: {SECRET}</p>
      <button type="button" onClick={() => setBroken(true)}>Show the next page</button>
    </div>
  );
}
function card() {
  const heading = screen.getByRole("heading", { level: 1, name: TITLE });
  return { heading, box: heading.closest("main") };
}

describe("an error while a page is drawn shows the card, never a blank page (E2, N649)", () => {
  test("at a child's first draw: the card - its heading has the focus and is described by its one sentence",
    async () => {
      const errors = consoleErrors();
      render(<DrawFailed><Throws code={[SECRET]} /></DrawFailed>);
      const { heading, box } = card();
      expect(heading).toHaveFocus();
      expect(document.title).toBe(`${TITLE} - Phishing Risk Console`);       // the page says what it shows (RA14 / RR8)
      expect(heading).toHaveAccessibleDescription(SAID);
      expect(within(box).getByText(SAID).tagName).toBe("P");
      expect(within(box).getAllByRole("button").map((b) => b.textContent)).toEqual(["Reload"]);
      // heard once: the focus brings it; no live region on the page says it again - the card itself included
      expect(screen.queryAllByRole("alert")).toEqual([]);
      expect(screen.queryAllByRole("status")).toEqual([]);
      expect(document.querySelectorAll("[aria-live]")).toHaveLength(0);
      expect(document.body.textContent).not.toContain("cannot draw");            // nothing of the error's own text
      expect(errors().some((line) => line.includes("cannot draw the codes list (1 codes)"))).toBe(true);
      expect(errors().filter((line) => line.includes(SECRET))).toEqual([]);      // what it was given: never
    });

  test("at a later draw: the card takes the place of what was shown", async () => {
    const errors = consoleErrors();
    const user = userEvent.setup();
    render(<DrawFailed><BreaksLater /></DrawFailed>);
    expect(screen.getByText(`Your recovery code: ${SECRET}`)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show the next page" }));
    const { heading } = card();
    expect(heading).toHaveFocus();
    expect(screen.queryByText(/Your recovery code/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Show the next page" })).toBeNull();
    expect(errors().some((line) => line.includes("Cannot read properties of null (reading 'id')"))).toBe(true);
  });

  test("the error is written to the browser's console - what failed and where, never what the page held",
    async () => {
      const errors = consoleErrors();
      const user = userEvent.setup();
      render(<DrawFailed><BreaksLater /></DrawFailed>);
      await user.click(screen.getByRole("button", { name: "Show the next page" }));
      card();
      const mine = errors().filter((line) => line.startsWith("The console could not draw this page:"));
      expect(mine).toHaveLength(1);
      expect(mine[0]).toContain("TypeError: Cannot read properties of null (reading 'id')");
      expect(mine[0]).toContain("BreaksLater");                                  // where: the components
      expect(errors().filter((line) => line.includes(SECRET))).toEqual([]);      // the page's text: never
    });

  test("its Reload reloads the page", async () => {
    consoleErrors();
    const user = userEvent.setup();
    const navigations = [];
    const heard = (e) => { if (e.type === "not-implemented") navigations.push(e.message); };
    globalThis.jsdom.virtualConsole.on("jsdomError", heard);
    onTestFinished(() => globalThis.jsdom.virtualConsole.off("jsdomError", heard));
    render(<DrawFailed><Throws code={[]} /></DrawFailed>);
    expect(navigations).toEqual([]);
    await user.click(within(card().box).getByRole("button", { name: "Reload" }));
    expect(navigations).toEqual(["Not implemented: navigation to another Document"]);
  });

  test("the whole console: a page it cannot draw shows the card - nothing of the console is left half drawn",
    async () => {
      const errors = consoleErrors();
      signIn({ email: "ana@example.test", role: "org_admin", tenant_id: "t1" });
      // No answer of the server is drawn unchecked any more - O4b closed the last one, the super administrator's
      // organisations (served here before it: a stored profile of another shape - now none, E2b; the overview's
      // summary - K2, OverviewShape.test.jsx; People's employees - Phase 8 P1, PeopleKeys.test.jsx). What fails here is
      // the browser's own date formatting, as an older browser that refuses an option does, while the Overview draws
      // when its scores were computed: a page it cannot draw. The console is drawn first, then the answer.
      const summary = deferred();
      const D = "/api/v1/tenants/t1/dashboard";
      fakeServer({ [`GET ${D}/summary`]: () => summary.promise, [`GET ${D}/departments`]: { body: [] },
                   [`GET ${D}/campaigns`]: { body: [] }, [`GET ${D}/trend`]: { body: { points: [] } } });
      render(<App />);
      await screen.findByRole("banner");
      const Real = Intl.DateTimeFormat;
      vi.stubGlobal("Intl", { ...Intl, DateTimeFormat: function Refuses(locales, options) {
        if (options?.dateStyle) throw new RangeError("dateStyle is not supported here");
        return new Real(locales, options);
      } });
      summary.resolve({ body: { employees: 4, scored: 4, campaigns: 1, band_distribution: { Low: 4 }, mean_hrs: 20,
        max_hrs: 30, mean_susceptibility: 10, employees_with_breached_submission: 0, scope: { department: null },
        scores_as_of: new Date().toISOString() } });
      await screen.findByRole("heading", { level: 1, name: TITLE });
      const { heading } = card();
      // the focus is moved by the card's effect, which runs after the heading is in the page: under a loaded run
      // the heading can be found first (a flake seen in FR1's full run) - wait for the move, as the user would
      await waitFor(() => expect(heading).toHaveFocus());
      expect(screen.queryByRole("banner")).toBeNull();
      expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
      expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(["Reload"]);
      expect(screen.queryAllByRole("alert")).toEqual([]);                        // no region of the console is left
      expect(screen.queryAllByRole("status")).toEqual([]);
      expect(errors().some((line) => line.startsWith(
        "The console could not draw this page: RangeError: dateStyle is not supported here"))).toBe(true);
      expect(errors().filter((line) => line.includes("ana@example.test"))).toEqual([]);   // the header held it: never
    });
});

// The card is drawn in the signed-out cards' layout, read from styles.css as reflow.test.js reads it: at 320 px
// it is the window's width less its padding, its sentence breaks anywhere and its button is as wide as the card.
test("at 320 px: the card's parts are the signed-out cards', which fit the width", () => {
  consoleErrors();
  render(<DrawFailed><Throws code={[]} /></DrawFailed>);
  const { heading, box } = card();
  expect(box.parentElement).toHaveClass("login-wrap");
  expect(box).toHaveClass("login-card", "panel");
  expect(heading).toHaveClass("login-title");
  expect(within(box).getByText(SAID)).toHaveClass("login-sub");
  expect(within(box).getByRole("button", { name: "Reload" })).toHaveClass("primary-btn");
  const css = readFileSync(join(process.cwd(), "src", "styles.css"), "utf-8");      // run from frontend/
  const rule = (selector) => css.match(new RegExp(`\\n${selector.replace(/\./g, "\\.")}\\s*\\{([^}]*)\\}`))?.[1] || "";
  // the card never wider than the window, and the page's side padding small (Phase 8, S10: his 430 px card and a
  // 32 px / 20 px padding, where it was 440 px and 24 px all round)
  expect(rule(".login-card")).toMatch(/width:\s*min\(\d+px,\s*100%\)/);
  expect(rule(".login-wrap")).toMatch(/padding:\s*\d+px 20px;/);
  expect(rule(".login-sub")).toMatch(/overflow-wrap:\s*anywhere/);
  expect(rule(".primary-btn")).toMatch(/width:\s*100%/);
});
