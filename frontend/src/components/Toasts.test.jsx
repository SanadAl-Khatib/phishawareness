// Phase 8, F5 (his 1.5, with the go's decision 3): short notes - toasts - for three things only:
// "Exported n selected people." and "Filters cleared." / "Selection cleared." (each with Undo: a state the page
// puts back on its own). The console's notices, banners and live regions stay as they are.
// F5b (the manager's finding on 6475718; WCAG 2.2.1, 2.1.1): an Undo has NO clock - it stays until it is used,
// dismissed or replaced by a newer Undo (one at a time); F8 takes the focus to it from anywhere in the page - the
// search field after "Clear filters" too - said in the toast's sentence and shown beside Undo. One polite region says
// each toast's sentence (filled after it is on the page - J2's Announce; again for the same words); the stack itself
// is no region. At most three, the newest first; a toast never takes the focus by itself; Undo and Dismiss give the
// focus back where it came from. A-12 = N1405 (the user's answer of 30 Nov): NO toast has a clock - an export's too
// stays until it is dismissed, by a Dismiss of its own (ToastsStay.test.jsx has the rest).
// The stack is inside `.shell` (so "Still there?" and every dialog put its Undo out of reach - F8 too), and a move to
// another view, organisation or account takes its toasts away: an Undo belongs to the page it was made on.
import React from "react";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import App from "../App.jsx";
import { toasts } from "../notify.js";
import { fakeServer, sections, signIn } from "../test/server.js";
import { rulesFor } from "../test/css.js";
import Toasts from "./Toasts.jsx";

const stack = () => document.querySelector(".toasts");
const said = () => [...stack().querySelectorAll(".toast")].map((t) => t.firstChild.textContent);
const sentence = () => document.querySelector(".toasts-said").textContent;
const pass = (ms) => act(() => { vi.advanceTimersByTime(ms); });
const f8 = () => fireEvent.keyDown(document.activeElement || document.body, { key: "F8" });

describe("the toasts (F5, F5b)", () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });
  const drawn = () => render(<main><button type="button">Before</button><Toasts /></main>);

  test("one polite region says each toast's sentence, once on the page; the stack is no region", () => {
    drawn();
    const region = document.querySelector(".toasts-said");
    expect(region).toHaveAttribute("aria-live", "polite");
    expect(stack()).not.toHaveAttribute("aria-live");
    expect(stack().querySelectorAll("[role], [aria-live]")).toHaveLength(0);
    act(() => { toasts.exported(12); });
    expect(said()).toEqual(["Exported 12 selected people."]);
    pass(100);
    // changed on purpose (A56-7): the stack's first toast said with no Undo shown says how F8 reaches its Dismiss
    expect(sentence()).toBe("Exported 12 selected people. Press F8 to reach Dismiss.");
    act(() => { toasts.filtersCleared(vi.fn()); });
    pass(100);
    expect(sentence()).toBe("Filters cleared. Press F8 to reach Undo.");
    act(() => { toasts.filtersCleared(vi.fn()); });                       // the same words again: said again
    expect(sentence()).toBe("");
    pass(100);
    expect(sentence()).toBe("Filters cleared. Press F8 to reach Undo.");
    fireEvent.click(within(stack()).getByRole("button", { name: "Undo" }));
    pass(100);
    expect(sentence()).toBe("");                                           // gone: nothing of it left to read
  });

  test("an export's toast is plain and exact - one person is a person - and stays until it is dismissed (A-12)", () => {
    drawn();
    act(() => { toasts.exported(1); });
    expect(said()).toEqual(["Exported 1 selected person."]);
    pass(60 * 60 * 1000);
    expect(said()).toEqual(["Exported 1 selected person."]);
    fireEvent.click(within(stack()).getByRole("button", { name: "Dismiss: Exported 1 selected person." }));
    expect(said()).toEqual([]);
  });

  test("an Undo has no clock: it stays until it is used - Undo puts back, once, and goes", () => {
    drawn();
    const undo = vi.fn();
    act(() => { toasts.filtersCleared(undo); });
    pass(60 * 60 * 1000);
    expect(said()).toEqual(["Filters cleared."]);
    const button = within(stack()).getByRole("button", { name: "Undo" });
    expect(button).toHaveAttribute("aria-keyshortcuts", "F8");
    expect(button.parentElement.querySelector("kbd")).toHaveTextContent("F8");
    expect(button.parentElement.querySelector("kbd")).toHaveAttribute("aria-hidden", "true");
    fireEvent.click(button);
    expect(undo).toHaveBeenCalledTimes(1);
    expect(said()).toEqual([]);
  });

  test("... or dismissed: it goes, and its Undo with it", () => {
    drawn();
    const undo = vi.fn();
    act(() => { toasts.selectionCleared(undo); });
    fireEvent.click(within(stack()).getByRole("button", { name: "Dismiss: Selection cleared." }));
    expect(said()).toEqual([]);
    expect(undo).not.toHaveBeenCalled();
  });

  test("... or replaced: one Undo at a time - a newer one takes the older one's place", () => {
    drawn();
    const first = vi.fn();
    act(() => {
      toasts.filtersCleared(first);
      toasts.exported(2);
      toasts.selectionCleared(vi.fn());
    });
    expect(said()).toEqual(["Selection cleared.", "Exported 2 selected people."]);
    expect(within(stack()).getAllByRole("button", { name: "Undo" })).toHaveLength(1);
    expect(first).not.toHaveBeenCalled();
  });

  test("at most three, the newest first", () => {
    drawn();
    act(() => {
      toasts.exported(1);
      toasts.exported(2);
      toasts.filtersCleared(vi.fn());
      toasts.exported(3);
    });
    expect(said()).toEqual(["Exported 3 selected people.", "Filters cleared.", "Exported 2 selected people."]);
  });

  test("a toast never takes the focus by itself", () => {
    drawn();
    const before = screen.getByRole("button", { name: "Before" });
    before.focus();
    act(() => { toasts.filtersCleared(vi.fn()); });
    expect(before).toHaveFocus();
  });

  // changed on purpose (A-4): with no Undo shown, F8 goes to the newest toast's Dismiss (it did nothing)
  test("F8 takes the focus to the newest Undo - from anywhere; with no toast it does nothing; with no Undo shown, to "
       + "the newest toast's Dismiss (A-4)", () => {
    drawn();
    const before = screen.getByRole("button", { name: "Before" });
    before.focus();
    f8();
    expect(before).toHaveFocus();
    act(() => { toasts.exported(3); });
    f8();
    expect(within(stack()).getByRole("button", { name: "Dismiss: Exported 3 selected people." })).toHaveFocus();
    act(() => { toasts.selectionCleared(vi.fn()); });
    f8();
    expect(within(stack()).getByRole("button", { name: "Undo" })).toHaveFocus();
  });

  test("F8 with a key held is not ours", () => {
    drawn();
    act(() => { toasts.filtersCleared(vi.fn()); });
    const before = screen.getByRole("button", { name: "Before" });
    before.focus();
    for (const held of [{ ctrlKey: true }, { altKey: true }, { shiftKey: true }, { metaKey: true }]) {
      fireEvent.keyDown(before, { key: "F8", ...held });
      expect(before).toHaveFocus();
    }
  });

  test("F8 does not reach into a page held out of reach (a dialog over it)", () => {
    render(<main><button type="button">Before</button><div inert=""><Toasts /></div></main>);
    act(() => { toasts.filtersCleared(vi.fn()); });
    const before = screen.getByRole("button", { name: "Before" });
    before.focus();
    f8();
    expect(before).toHaveFocus();
  });

  test("no toast has a clock: pointing at the stack, or holding the focus in it, changes nothing - nor does a toast "
       + "that came meanwhile (A-12)", () => {
    drawn();
    act(() => { toasts.exported(5); });
    pass(2000);
    fireEvent.mouseEnter(stack());
    act(() => { toasts.exported(4); });
    pass(60000);
    fireEvent.mouseLeave(stack());
    pass(60000);
    expect(said()).toEqual(["Exported 4 selected people.", "Exported 5 selected people."]);
    act(() => { toasts.selectionCleared(vi.fn()); });
    act(() => { within(stack()).getByRole("button", { name: "Undo" }).focus(); });
    pass(60000);
    act(() => { screen.getByRole("button", { name: "Before" }).focus(); });
    pass(60000);
    expect(said()).toEqual(["Selection cleared.", "Exported 4 selected people.", "Exported 5 selected people."]);
  });

  test("the focus that went to Undo - or Dismiss - goes back where it came from", () => {
    drawn();
    const before = screen.getByRole("button", { name: "Before" });
    act(() => { toasts.filtersCleared(vi.fn()); });
    act(() => { before.focus(); });
    f8();
    fireEvent.click(within(stack()).getByRole("button", { name: "Undo" }));
    expect(before).toHaveFocus();
    act(() => { toasts.exported(1); });
    act(() => { within(stack()).getByRole("button", { name: "Dismiss: Exported 1 selected person." }).focus(); });
    fireEvent.click(within(stack()).getByRole("button", { name: "Dismiss: Exported 1 selected person." }));
    expect(said()).toEqual([]);
    expect(before).toHaveFocus();                                          // an export's Dismiss too (A-12)
    act(() => { toasts.selectionCleared(vi.fn()); });
    f8();
    fireEvent.click(within(stack()).getByRole("button", { name: "Dismiss: Selection cleared." }));
    expect(before).toHaveFocus();
  });

  test("only the go's three: the bus says nothing else", () => {
    expect(Object.keys(toasts).sort()).toEqual(["exported", "filtersCleared", "selectionCleared"]);
    expect(Object.isFrozen(toasts)).toBe(true);
    const source = readFileSync(join(process.cwd(), "src", "notify.js"), "utf-8");
    expect(source.match(/^export /gm)).toHaveLength(2);                   // toasts and listen: no toast has a time (A-12)
  });

  test("their look: at the page's corner, over the content and under every dialog and drawer; the key beside Undo", () => {
    expect(rulesFor(".toasts")).toMatch(/position:\s*fixed/);
    expect(rulesFor(".toasts")).toMatch(/z-index:\s*30/);
    expect(rulesFor(".toast")).toMatch(/box-shadow:\s*var\(--shadow\)/);
    expect(rulesFor(".toast kbd")).toMatch(/font-family:\s*var\(--mono\)/);
  });
});

describe("the toasts in the console (F5)", () => {
  test("the stack is inside the shell - out of reach with it - and a move takes its toasts away", async () => {
    signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
    fakeServer(Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
      (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, { status: 500, body: { detail: "not in this test" } }])));
    render(<App />);
    const user = userEvent.setup();
    await screen.findByRole("banner");
    expect(stack().closest(".shell")).not.toBeNull();
    act(() => { toasts.exported(5); });
    expect(said()).toEqual(["Exported 5 selected people."]);
    await user.click(within(sections()).getByRole("link", { name: "People" }));
    expect(said()).toEqual([]);
  });
});
