// Phase 8, the review's A56c-3 (the accessibility review of 6 Dec, the console's half; the manager's message of 02:00):
// A56b-5 took a press of a toast's Dismiss or Undo for a pointer's when its click had a count - and a screen reader's
// press can carry one too (NVDA and JAWS with Firefox; TalkBack in Chrome on Android). For them the focus went back
// without the page moving to it, and - when it came from nowhere (F8 pressed with the focus on the page, the way the
// console teaches) - it was LEFT ON THE PAGE BODY, their place gone (the house's rule: never the body - A-12, A-14, T8).
// Now (N1947) a press is a pointer's only when a real pointer went down on that same button just before - not a screen
// reader's virtual one (no size, but on Android; TalkBack's 1 x 1 "mouse" with no pressure: React Aria's
// `isVirtualPointerEvent`) - and its click has a count; any other press is the keyboard's. And (N1948, the finding's
// smallest fix) a press taken as a pointer's never leaves the focus on the page body either: where it would, the view's
// name takes it, without scrolling. Only the browser's focus() is watched (it calls through); the events are a
// person's - or a screen reader's, as those readers send them.
import React from "react";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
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
// a mouse's button going down (Chrome: 1 x 1, pressure 0.5 while a button is down); TalkBack's virtual one; none at all
const MOUSE = { pointerType: "mouse", width: 1, height: 1, pressure: 0.5 };
const TALKBACK = { pointerType: "mouse", width: 1, height: 1, pressure: 0, detail: 0 };
const NO_SIZE = { pointerType: "touch", width: 0, height: 0, pressure: 0.5 };
// two toasts, the focus on `from` (a control, or nothing), then F8: the newest's Dismiss has the focus
function twoToastsAndF8(from) {
  drawn();
  act(() => { toasts.exported(1); toasts.exported(2); });
  act(() => { if (from) from().focus(); else document.activeElement.blur(); });
  fireEvent.keyDown(document.body, { key: "F8" });
  const dismiss = dismissOf("Exported 2 selected people.");
  expect(dismiss).toHaveFocus();
  return dismiss;
}

describe("a screen reader's press is the keyboard's - its click count is not a pointer (A56c-3, N1947)", () => {
  test("NVDA or JAWS with Firefox, after F8 from the page: a click with a count, no pointer gone down - the view's "
    + "name takes the focus, never the page body", () => {
    const dismiss = twoToastsAndF8(null);
    const top = vi.spyOn(heading(), "focus");
    fireEvent.click(dismiss, { detail: 1 });
    expect(said()).toEqual(["Exported 1 selected person."]);
    expect(heading()).toHaveFocus();
    expect(top).toHaveBeenCalledWith();
  });

  test("... after F8 from a control: back there as a focus is - the page moved to it", () => {
    const dismiss = twoToastsAndF8(before);
    const back = vi.spyOn(before(), "focus");
    fireEvent.click(dismiss, { detail: 1 });
    expect(before()).toHaveFocus();
    expect(back).toHaveBeenCalledWith();
    expect(back).not.toHaveBeenCalledWith({ preventScroll: true });
  });

  test("TalkBack: its press brings a virtual pointer (1 x 1, no pressure) - the keyboard's way", () => {
    const dismiss = twoToastsAndF8(before);
    const back = vi.spyOn(before(), "focus");
    fireEvent.pointerDown(dismiss, TALKBACK);
    fireEvent.click(dismiss, { detail: 1 });
    expect(back).toHaveBeenCalledWith();
    expect(back).not.toHaveBeenCalledWith({ preventScroll: true });
  });

  test("a pointer of no size (a screen reader's, off Android): the keyboard's way", () => {
    const dismiss = twoToastsAndF8(before);
    const back = vi.spyOn(before(), "focus");
    fireEvent.pointerDown(dismiss, NO_SIZE);
    fireEvent.click(dismiss, { detail: 1 });
    expect(back).toHaveBeenCalledWith();
  });

  test("on Android a touch of no size is a finger's (React Aria's rule): a pointer's - back without scrolling", () => {
    vi.spyOn(navigator, "userAgent", "get").mockReturnValue(
      "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36");
    const dismiss = twoToastsAndF8(before);
    const back = vi.spyOn(before(), "focus");
    fireEvent.pointerDown(dismiss, NO_SIZE);
    fireEvent.click(dismiss, { detail: 1 });
    expect(back).toHaveBeenCalledWith({ preventScroll: true });
  });

  test("a pointer gone down on ANOTHER button (pressed, then dragged off) does not make this press a pointer's", () => {
    drawn();
    const undone = vi.fn();
    act(() => { toasts.exported(1); toasts.selectionCleared(undone); });
    act(() => { before().focus(); });
    fireEvent.pointerDown(within(stack()).getByRole("button", { name: "Undo" }), MOUSE);     // released elsewhere
    fireEvent.keyDown(document.body, { key: "F8" });                                       // F8: to the Undo shown
    const dismiss = dismissOf("Exported 1 selected person.");
    act(() => { dismiss.focus(); });
    const back = vi.spyOn(before(), "focus");
    fireEvent.click(dismiss, { detail: 1 });
    expect(back).toHaveBeenCalledWith();
    expect(undone).not.toHaveBeenCalled();
  });

  test("a real pointer gone down on the button, then a key's press (Enter: no count): the keyboard's way", () => {
    const dismiss = twoToastsAndF8(before);
    const back = vi.spyOn(before(), "focus");
    fireEvent.pointerDown(dismiss, MOUSE);                                    // dragged off: no click
    fireEvent.click(dismiss, { detail: 0 });                                  // then Enter
    expect(back).toHaveBeenCalledWith();
  });
});

describe("a pointer's press still moves no page - and never leaves the focus on the page body (A56b-5; N1948)", () => {
  test("a real pointer went down on the button, then its click: back without scrolling", () => {
    const dismiss = twoToastsAndF8(before);
    const back = vi.spyOn(before(), "focus");
    fireEvent.pointerDown(dismiss, MOUSE);
    fireEvent.click(dismiss, { detail: 1 });
    expect(before()).toHaveFocus();
    expect(back).toHaveBeenCalledWith({ preventScroll: true });
    expect(back).not.toHaveBeenCalledWith();
  });

  test("where it came from is gone: the view's name takes the focus without scrolling - not the page body", () => {
    const dismiss = twoToastsAndF8(before);
    before().remove();                                                        // a row cleared meanwhile
    const top = vi.spyOn(heading(), "focus");
    fireEvent.pointerDown(dismiss, MOUSE);
    fireEvent.click(dismiss, { detail: 1 });
    expect(heading()).toHaveFocus();
    expect(top).toHaveBeenCalledWith({ preventScroll: true });
    expect(top).not.toHaveBeenCalledWith();
  });
});
