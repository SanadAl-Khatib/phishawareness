// Phase 8, the accessibility re-review's A-4: with no clock (A-12), a toast without Undo stays until its Dismiss is
// pressed - and the keyboard reached that Dismiss only at the very end of the Tab order (the stack is the last thing
// in the page; F8 went to an Undo only). Now F8 takes the focus to the toasts: to the Undo shown, as before - else to
// the newest toast's Dismiss; the one button F8 reaches says so (aria-keyshortcuts). An Undo toast's sentence stays as
// it is ("Press F8 to reach Undo."). Only the keys are a person's.
import React from "react";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, test, vi } from "vitest";
import { toasts } from "../notify.js";
import Toasts from "./Toasts.jsx";

const stack = () => document.querySelector(".toasts");
const said = () => [...stack().querySelectorAll(".toast")].map((t) => t.firstChild.textContent);
const f8 = () => fireEvent.keyDown(document.activeElement || document.body, { key: "F8" });
const keyed = () => [...stack().querySelectorAll('[aria-keyshortcuts="F8"]')]
  .map((b) => b.getAttribute("aria-label") || b.textContent);
const drawn = () => render(
  <main><h1 tabIndex={-1}>People</h1><button type="button">Before</button><Toasts /></main>);
const before = () => screen.getByRole("button", { name: "Before" });

describe("F8 reaches a toast without Undo too (A-4)", () => {
  test("no Undo shown: F8 takes the focus to the newest toast's Dismiss", () => {
    drawn();
    act(() => { toasts.exported(1); toasts.exported(2); });
    before().focus();
    f8();
    expect(within(stack()).getByRole("button", { name: "Dismiss: Exported 2 selected people." })).toHaveFocus();
  });

  test("... and Enter there: that toast goes, the focus back where it was", () => {
    drawn();
    act(() => { toasts.exported(1); toasts.exported(2); });
    before().focus();
    f8();
    fireEvent.click(document.activeElement);
    expect(said()).toEqual(["Exported 1 selected person."]);
    expect(before()).toHaveFocus();
  });

  test("an Undo shown - also under a newer toast without one: F8 takes the focus to the Undo, as before", () => {
    drawn();
    act(() => { toasts.filtersCleared(vi.fn()); toasts.exported(2); });
    before().focus();
    f8();
    expect(within(stack()).getByRole("button", { name: "Undo" })).toHaveFocus();
  });

  test("the one button F8 reaches says so: the Undo when one is shown, else the newest toast's Dismiss", () => {
    drawn();
    act(() => { toasts.exported(1); toasts.exported(2); });
    expect(keyed()).toEqual(["Dismiss: Exported 2 selected people."]);
    act(() => { toasts.filtersCleared(vi.fn()); });
    expect(keyed()).toEqual(["Undo"]);
    act(() => { toasts.exported(3); });
    expect(keyed()).toEqual(["Undo"]);
  });

  test("no toast: F8 does nothing; a page held out of reach: nothing either", () => {
    drawn();
    before().focus();
    f8();
    expect(before()).toHaveFocus();
  });

  test("... held out of reach (a dialog over the page): F8 does not reach a Dismiss either", () => {
    render(<main><button type="button">Before</button><div inert=""><Toasts /></div></main>);
    act(() => { toasts.exported(2); });
    before().focus();
    f8();
    expect(before()).toHaveFocus();
  });
});
