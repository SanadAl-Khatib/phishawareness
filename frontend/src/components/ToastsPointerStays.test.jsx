// Phase 8, the review's A56b-5 (the accessibility review; A56-1's consequence): in a window 480 px tall or less the
// toasts are drawn at the content's end, in the page's flow (A56-1). A person at 400 % zoom with a mouse scrolls down to
// them and clicks one's "x": the focus the press put on it went back where it came from - or, from nowhere, to the
// view's heading - by a focus() that scrolls, so the page jumped back up and the other toasts went out of sight again:
// three toasts, three trips. Now a Dismiss or Undo pressed by a pointer (a real pointer gone down on it, and a click with
// a count - A56c-3, N1947) gives the focus back without moving the page - and a focus that came from nowhere goes to the
// heading without moving it (N1948: never the page body; it was left there - N1935 - until A56c-3 showed a screen
// reader's press taken for a pointer's losing its place there). By keyboard nothing changes: back where it came from,
// as a focus is, else the heading - never the page body (A-12).
// Only the browser's focus() is watched (it calls through); the keys and the pointer are a person's.
import React from "react";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { toasts } from "../notify.js";
import Toasts from "./Toasts.jsx";

const stack = () => document.querySelector(".toasts");
const said = () => [...stack().querySelectorAll(".toast")].map((t) => t.firstChild.textContent);
const drawn = () => render(
  <main><h1 tabIndex={-1}>People</h1><button type="button">Before</button><Toasts /></main>);
const heading = () => screen.getByRole("heading", { name: "People" });
const before = () => screen.getByRole("button", { name: "Before" });
const dismissOf = (words) => within(stack()).getByRole("button", { name: `Dismiss: ${words}` });

describe("a toast taken away by a pointer does not move the page (A56b-5, the portal's N1750)", () => {
  test("a Dismiss clicked: the focus goes back where it came from without scrolling - the other toasts stay in "
    + "sight", async () => {
    drawn();
    const user = userEvent.setup();
    act(() => { toasts.exported(1); toasts.exported(2); });
    act(() => { before().focus(); });
    const back = vi.spyOn(before(), "focus");
    await user.click(dismissOf("Exported 2 selected people."));         // the press puts the focus on it first
    expect(said()).toEqual(["Exported 1 selected person."]);
    expect(before()).toHaveFocus();
    expect(back).toHaveBeenCalledWith({ preventScroll: true });
    expect(back).not.toHaveBeenCalledWith();
  });

  test("an Undo clicked: the same", async () => {
    drawn();
    const user = userEvent.setup();
    const undone = vi.fn();
    act(() => { toasts.selectionCleared(undone); });
    act(() => { before().focus(); });
    const back = vi.spyOn(before(), "focus");
    await user.click(within(stack()).getByRole("button", { name: "Undo" }));
    expect(undone).toHaveBeenCalledTimes(1);
    expect(before()).toHaveFocus();
    expect(back).toHaveBeenCalledWith({ preventScroll: true });
  });

  test("clicked when the focus came from nowhere (the page body): the heading takes it without scrolling - the page "
    + "stays where it is, and the focus is not left on the page body (N1948)", async () => {
    drawn();
    const user = userEvent.setup();
    act(() => { toasts.exported(1); toasts.exported(2); });
    act(() => { document.activeElement.blur(); });
    const top = vi.spyOn(heading(), "focus");
    await user.click(dismissOf("Exported 2 selected people."));
    expect(said()).toEqual(["Exported 1 selected person."]);
    expect(top).toHaveBeenCalledWith({ preventScroll: true });
    expect(top).not.toHaveBeenCalledWith();
    expect(heading()).toHaveFocus();
  });

  test("by keyboard nothing changes: back where it came from as a focus is (scrolled into view); from nowhere, the "
    + "view's heading - never the page body", async () => {
    drawn();
    const user = userEvent.setup();
    act(() => { toasts.exported(1); toasts.exported(2); });
    act(() => { before().focus(); });
    const back = vi.spyOn(before(), "focus");
    await user.keyboard("{F8}");
    expect(dismissOf("Exported 2 selected people.")).toHaveFocus();
    await user.keyboard("{Enter}");                                       // a click with no count
    expect(before()).toHaveFocus();
    expect(back).toHaveBeenCalledWith();
    expect(back).not.toHaveBeenCalledWith({ preventScroll: true });
    act(() => { document.activeElement.blur(); });
    await user.keyboard("{F8}");
    expect(dismissOf("Exported 1 selected person.")).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(said()).toEqual([]);
    expect(heading()).toHaveFocus();
  });

  test("a pointer's press is judged for its own toast only: one that took no focus (Safari's click) leaves no mark on "
    + "a toast pushed out later while its Dismiss has the keyboard's focus - the heading, not the page body", () => {
    drawn();
    act(() => { toasts.exported(1); toasts.exported(2); });
    const first = dismissOf("Exported 2 selected people.");
    // a click that takes no focus - Safari's, its pointer gone down on the button first (A56c-3)
    fireEvent.pointerDown(first, { pointerType: "mouse", width: 1, height: 1, pressure: 0.5 });
    fireEvent.click(first, { detail: 1 });
    expect(said()).toEqual(["Exported 1 selected person."]);
    act(() => { document.activeElement.blur(); });
    fireEvent.keyDown(document.body, { key: "F8" });
    expect(dismissOf("Exported 1 selected person.")).toHaveFocus();
    act(() => { toasts.exported(3); toasts.exported(4); });
    act(() => { toasts.exported(5); });                                   // a fourth: the oldest goes - the focused one
    expect(said()).toEqual(["Exported 5 selected people.", "Exported 4 selected people.",
                            "Exported 3 selected people."]);
    expect(heading()).toHaveFocus();
  });
});
