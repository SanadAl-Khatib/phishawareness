// Phase 8, F5 (his 1.5, with the go's decision 3): short notes that come and go - toasts - for three things only:
// "Exported n selected people." (4.5 s) and "Filters cleared." / "Selection cleared." (8 s, each with Undo: a state the
// page puts back on its own). The console's notices, banners and live regions stay as they are. One polite region for
// the stack - never a status region per toast, which some readers say twice; at most three, the newest first; a toast
// never takes the focus; its time stands still while it is pointed at or holds the focus; Undo puts back and goes - and
// after its time does nothing; the focus that went to Undo goes back where it came from. The stack is inside `.shell`
// (so "Still there?" and every dialog put its Undo out of reach with the rest of the page), and a move to another view,
// organisation or account takes its toasts away: an Undo belongs to the page it was made on. Timers are faked.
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
const pass = (ms) => act(() => { vi.advanceTimersByTime(ms); });

describe("the toasts (F5)", () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });
  const drawn = () => render(<main><button type="button">Before</button><Toasts /></main>);

  test("one polite region holds the stack, on the page from the start; no toast is a region of its own", () => {
    drawn();
    expect(stack()).toHaveAttribute("aria-live", "polite");
    expect(stack()).toBeEmptyDOMElement();
    act(() => { toasts.exported(12); });
    expect(said()).toEqual(["Exported 12 selected people."]);
    expect(stack().querySelectorAll("[role], [aria-live]")).toHaveLength(0);
  });

  test("an export's toast is plain and exact - one person is a person - and goes after 4.5 s", () => {
    drawn();
    act(() => { toasts.exported(1); });
    expect(said()).toEqual(["Exported 1 selected person."]);
    pass(4499);
    expect(said()).toEqual(["Exported 1 selected person."]);
    pass(1);
    expect(said()).toEqual([]);
  });

  test("Filters cleared: Undo puts them back, once, and the toast goes; untouched it stays 8 s", () => {
    drawn();
    const undo = vi.fn();
    act(() => { toasts.filtersCleared(undo); });
    expect(said()).toEqual(["Filters cleared."]);
    pass(7999);
    fireEvent.click(within(stack()).getByRole("button", { name: "Undo" }));
    expect(undo).toHaveBeenCalledTimes(1);
    expect(said()).toEqual([]);
    act(() => { toasts.selectionCleared(vi.fn()); });
    expect(said()).toEqual(["Selection cleared."]);
    pass(8000);
    expect(said()).toEqual([]);
  });

  test("Undo after the toast's time does nothing", () => {
    drawn();
    const undo = vi.fn();
    act(() => { toasts.selectionCleared(undo); });
    const button = within(stack()).getByRole("button", { name: "Undo" });
    pass(8000);
    fireEvent.click(button);
    expect(undo).not.toHaveBeenCalled();
  });

  test("at most three, the newest first - the oldest goes, its Undo with it", () => {
    drawn();
    const first = vi.fn();
    act(() => {
      toasts.filtersCleared(first);
      toasts.exported(2);
      toasts.selectionCleared(vi.fn());
      toasts.exported(3);
    });
    expect(said()).toEqual(["Exported 3 selected people.", "Selection cleared.", "Exported 2 selected people."]);
    expect(within(stack()).getAllByRole("button", { name: "Undo" })).toHaveLength(1);
    pass(8000);
    expect(first).not.toHaveBeenCalled();
  });

  test("a toast never takes the focus", () => {
    drawn();
    const before = screen.getByRole("button", { name: "Before" });
    before.focus();
    act(() => { toasts.filtersCleared(vi.fn()); });
    expect(before).toHaveFocus();
  });

  test("its time stands still while it is pointed at, or holds the focus - and goes on with what was left", () => {
    drawn();
    act(() => { toasts.filtersCleared(vi.fn()); });
    pass(5000);
    fireEvent.mouseEnter(stack());
    pass(60000);
    expect(said()).toEqual(["Filters cleared."]);
    fireEvent.mouseLeave(stack());
    pass(2999);
    expect(said()).toEqual(["Filters cleared."]);
    pass(1);
    expect(said()).toEqual([]);
    act(() => { toasts.selectionCleared(vi.fn()); });
    const undo = within(stack()).getByRole("button", { name: "Undo" });
    act(() => { undo.focus(); });
    pass(60000);
    expect(said()).toEqual(["Selection cleared."]);
    act(() => { screen.getByRole("button", { name: "Before" }).focus(); });
    pass(7999);
    expect(said()).toEqual(["Selection cleared."]);
    pass(1);
    expect(said()).toEqual([]);
  });

  test("a toast that comes while the stack is held waits too", () => {
    drawn();
    fireEvent.mouseEnter(stack());
    act(() => { toasts.exported(4); });
    pass(60000);
    expect(said()).toEqual(["Exported 4 selected people."]);
    fireEvent.mouseLeave(stack());
    pass(4500);
    expect(said()).toEqual([]);
  });

  test("the focus that went to Undo goes back where it came from", () => {
    drawn();
    const before = screen.getByRole("button", { name: "Before" });
    act(() => { toasts.filtersCleared(vi.fn()); });
    const undo = within(stack()).getByRole("button", { name: "Undo" });
    act(() => { before.focus(); });
    act(() => { undo.focus(); });
    fireEvent.click(undo);
    expect(before).toHaveFocus();
    act(() => { toasts.exported(1); });                                   // the stack holds no time any more
    pass(4500);
    expect(said()).toEqual([]);
  });

  test("only the go's three: the bus says nothing else", () => {
    expect(Object.keys(toasts).sort()).toEqual(["exported", "filtersCleared", "selectionCleared"]);
    expect(Object.isFrozen(toasts)).toBe(true);
    const source = readFileSync(join(process.cwd(), "src", "notify.js"), "utf-8");
    expect(source.match(/^export /gm)).toHaveLength(4);                   // toasts, listen and the two times
  });

  test("their look: at the page's corner, over the content and under every dialog and drawer", () => {
    expect(rulesFor(".toasts")).toMatch(/position:\s*fixed/);
    expect(rulesFor(".toasts")).toMatch(/z-index:\s*30/);
    expect(rulesFor(".toast")).toMatch(/box-shadow:\s*var\(--shadow\)/);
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
