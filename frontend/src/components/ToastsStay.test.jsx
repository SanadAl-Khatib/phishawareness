// Phase 8's fix round, A-12 = N1405 (the user's answer of 30 Nov, "1. A"): every toast stays until it is dismissed.
// The export's toast went after 4.5 s, and nothing in it could hold it from the keyboard (WCAG 2.2.1). Now no toast
// has a clock, and every toast has a Dismiss named with its words. At most three are shown: when a fourth comes, the
// oldest toast without Undo goes - an Undo stays until it is used, dismissed or replaced by a newer one (F5b; N1550).
// A Dismiss pressed by keyboard gives the focus back where it came from - or, that gone, to the view's heading: never
// to the page body (the rule of A-14 and T8). Only the clock is faked; the keys are a person's.
import React from "react";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, test, vi } from "vitest";
import { toasts } from "../notify.js";
import { rulesFor } from "../test/css.js";
import Toasts from "./Toasts.jsx";

const stack = () => document.querySelector(".toasts");
const said = () => [...stack().querySelectorAll(".toast")].map((t) => t.firstChild.textContent);
const HOUR = 60 * 60 * 1000;
const drawn = () => render(
  <main><h1 tabIndex={-1}>People</h1><button type="button">Before</button><Toasts /></main>);
const heading = () => screen.getByRole("heading", { name: "People" });

describe("every toast stays until it is dismissed (A-12 = N1405)", () => {
  afterEach(() => { vi.useRealTimers(); });

  test("an export's toast has no clock: an hour later it is there - pointed at or not, the focus in it or not", () => {
    vi.useFakeTimers();
    drawn();
    act(() => { toasts.exported(3); });
    act(() => { vi.advanceTimersByTime(HOUR); });
    expect(said()).toEqual(["Exported 3 selected people."]);
    expect(vi.getTimerCount()).toBe(0);                                   // nothing is timed at all
    fireEvent.mouseEnter(stack());
    act(() => { vi.advanceTimersByTime(HOUR); });
    fireEvent.mouseLeave(stack());
    act(() => { within(stack()).getByRole("button", { name: "Dismiss: Exported 3 selected people." }).focus(); });
    act(() => { vi.advanceTimersByTime(HOUR); });
    act(() => { screen.getByRole("button", { name: "Before" }).focus(); });
    act(() => { vi.advanceTimersByTime(HOUR); });
    expect(said()).toEqual(["Exported 3 selected people."]);
    expect(vi.getTimerCount()).toBe(0);
  });

  test("every toast has a Dismiss of its own, named with its words; it takes that toast away, and only it", () => {
    drawn();
    act(() => {
      toasts.exported(1);
      toasts.filtersCleared(vi.fn());
      toasts.exported(2);
    });
    for (const toast of stack().querySelectorAll(".toast")) {
      expect(within(toast).getAllByRole("button", { name: /^Dismiss/ }).map((b) => b.getAttribute("aria-label")))
        .toEqual([`Dismiss: ${toast.firstChild.textContent}`]);
    }
    expect(within(stack()).getByRole("button", { name: "Dismiss: Exported 2 selected people." }))
      .toHaveTextContent("\u00d7");
    fireEvent.click(within(stack()).getByRole("button", { name: "Dismiss: Exported 1 selected person." }));
    expect(said()).toEqual(["Exported 2 selected people.", "Filters cleared."]);
    fireEvent.click(within(stack()).getByRole("button", { name: "Dismiss: Exported 2 selected people." }));
    expect(said()).toEqual(["Filters cleared."]);
  });

  test("at most three: the oldest toast WITHOUT Undo goes - an Undo stays until it is used, dismissed or replaced "
       + "(N1550)", () => {
    drawn();
    const undo = vi.fn();
    act(() => {
      toasts.filtersCleared(undo);
      toasts.exported(1);
      toasts.exported(2);
      toasts.exported(3);
    });
    expect(said()).toEqual(["Exported 3 selected people.", "Exported 2 selected people.", "Filters cleared."]);
    act(() => { toasts.exported(4); });
    expect(said()).toEqual(["Exported 4 selected people.", "Exported 3 selected people.", "Filters cleared."]);
    fireEvent.click(within(stack()).getByRole("button", { name: "Undo" }));
    expect(undo).toHaveBeenCalledTimes(1);
    act(() => {
      toasts.exported(5);
      toasts.exported(6);
    });
    expect(said()).toEqual(["Exported 6 selected people.", "Exported 5 selected people.",
                            "Exported 4 selected people."]);                // none with Undo: the oldest goes
  });

  test("a Dismiss pressed by keyboard gives the focus back where it came from", async () => {
    drawn();
    const user = userEvent.setup();
    act(() => { toasts.exported(3); });
    const before = screen.getByRole("button", { name: "Before" });
    act(() => { before.focus(); });
    await user.tab();                                                      // the stack is last in the Tab order
    expect(within(stack()).getByRole("button", { name: "Dismiss: Exported 3 selected people." })).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(said()).toEqual([]);
    expect(before).toHaveFocus();
  });

  test("... and when that has gone meanwhile, to the view's heading - never to the page body", async () => {
    drawn();
    const user = userEvent.setup();
    act(() => { toasts.selectionCleared(vi.fn()); });
    const after = document.body.appendChild(document.createElement("button"));
    after.textContent = "After";
    act(() => { after.focus(); });
    await user.tab({ shift: true });                                       // back into the stack from the page's end
    expect(within(stack()).getByRole("button", { name: "Dismiss: Selection cleared." })).toHaveFocus();
    after.remove();
    await user.keyboard("{Enter}");
    expect(said()).toEqual([]);
    expect(document.activeElement).not.toBe(document.body);
    expect(heading()).toHaveFocus();
  });

  test("... and when it came from nowhere (the page body), to the view's heading too", async () => {
    drawn();
    const user = userEvent.setup();
    act(() => { toasts.selectionCleared(vi.fn()); });
    act(() => { document.activeElement.blur(); });
    expect(document.activeElement).toBe(document.body);
    await user.tab({ shift: true });                                       // from the body, back to the page's end
    expect(within(stack()).getByRole("button", { name: "Dismiss: Selection cleared." })).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(said()).toEqual([]);
    expect(heading()).toHaveFocus();
  });

  test("a focus the person took out of the stack stays where they put it - the page body too", () => {
    drawn();
    act(() => { toasts.exported(1); });
    act(() => { screen.getByRole("button", { name: "Before" }).focus(); });
    act(() => { within(stack()).getByRole("button", { name: "Dismiss: Exported 1 selected person." }).focus(); });
    act(() => { document.activeElement.blur(); });                       // a click on the page's empty space
    act(() => { toasts.exported(2); });
    fireEvent.click(within(stack()).getByRole("button", { name: "Dismiss: Exported 1 selected person." }));
    expect(said()).toEqual(["Exported 2 selected people."]);
    expect(document.activeElement).toBe(document.body);                  // a click that takes no focus (Safari's)
  });

  test("its look: a toast without Undo has its Dismiss at its end, as an Undo toast has its buttons", () => {
    expect(rulesFor(".toast > span + .btn-ghost")).toMatch(/margin-left:\s*auto/);
  });
});
